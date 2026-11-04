"""TPC-DS / TINY / SF1-scale → Iceberg mart on MinIO.

Usage:
  TPC_DS_TINY=1              .venv/bin/python -m warehouse.seed   # fast CI pack
  TPC_DS_TINY=0 TPC_DS_SCALE=1 .venv/bin/python -m warehouse.seed # SF1-scale (~millions)

Prefers DuckDB TPC-DS `dsdgen` when the tpcds extension is available; otherwise
generates an SF1-scale synthetic mart (same order of magnitude).
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import pyarrow as pa
from pyiceberg.catalog.sql import SqlCatalog
from pyiceberg.schema import Schema
from pyiceberg.types import (
    DateType,
    DoubleType,
    LongType,
    NestedField,
    StringType,
)

from services.catalog.iceberg_catalog import catalog_properties, ensure_namespace
from warehouse.sf1_scale_mart import build_sf1_scale_tables
from warehouse.tiny_mart import build_tiny_tables

ROOT = Path(__file__).resolve().parents[1]
SEED_DATA = Path(__file__).resolve().parent / "seed_data"
APPEND_BATCH = 250_000

SCHEMAS: dict[str, Schema] = {
    "dim_date": Schema(
        NestedField(1, "date_key", DateType(), required=False),
        NestedField(2, "cal_date", DateType(), required=False),
        NestedField(3, "fiscal_year", LongType(), required=False),
        NestedField(4, "fiscal_quarter", LongType(), required=False),
        NestedField(5, "fiscal_week", LongType(), required=False),
        NestedField(6, "iso_week", LongType(), required=False),
    ),
    "dim_store": Schema(
        NestedField(1, "store_id", LongType(), required=False),
        NestedField(2, "store_name", StringType(), required=False),
        NestedField(3, "region", StringType(), required=False),
        NestedField(4, "open_date", DateType(), required=False),
        NestedField(5, "close_date", DateType(), required=False),
    ),
    "dim_warehouse": Schema(
        NestedField(1, "warehouse_id", LongType(), required=False),
        NestedField(2, "region", StringType(), required=False),
    ),
    "dim_item": Schema(
        NestedField(1, "item_id", LongType(), required=False),
        NestedField(2, "item_name", StringType(), required=False),
        NestedField(3, "category", StringType(), required=False),
        NestedField(4, "brand", StringType(), required=False),
        NestedField(5, "class", StringType(), required=False),
    ),
    "dim_customer": Schema(
        NestedField(1, "customer_id", LongType(), required=False),
        NestedField(2, "segment", StringType(), required=False),
    ),
    "dim_promotion": Schema(
        NestedField(1, "promo_id", LongType(), required=False),
        NestedField(2, "promo_name", StringType(), required=False),
        NestedField(3, "status", StringType(), required=False),
        NestedField(4, "owner", StringType(), required=False),
        NestedField(5, "start_date", DateType(), required=False),
        NestedField(6, "end_date", DateType(), required=False),
        NestedField(7, "mechanic", StringType(), required=False),
    ),
    "fact_store_sales": Schema(
        NestedField(1, "sale_date", DateType(), required=False),
        NestedField(2, "store_id", LongType(), required=False),
        NestedField(3, "item_id", LongType(), required=False),
        NestedField(4, "customer_id", LongType(), required=False),
        NestedField(5, "promo_id", LongType(), required=False),
        NestedField(6, "quantity", LongType(), required=False),
        NestedField(7, "net_paid", DoubleType(), required=False),
        NestedField(8, "cost", DoubleType(), required=False),
        NestedField(9, "ext_sales", DoubleType(), required=False),
        NestedField(10, "channel", StringType(), required=False),
    ),
    "fact_store_returns": Schema(
        NestedField(1, "return_date", DateType(), required=False),
        NestedField(2, "store_id", LongType(), required=False),
        NestedField(3, "item_id", LongType(), required=False),
        NestedField(4, "ticket_ref", LongType(), required=False),
        NestedField(5, "return_amt", DoubleType(), required=False),
        NestedField(6, "return_qty", LongType(), required=False),
    ),
    "fact_inventory": Schema(
        NestedField(1, "inv_date", DateType(), required=False),
        NestedField(2, "warehouse_id", LongType(), required=False),
        NestedField(3, "item_id", LongType(), required=False),
        NestedField(4, "on_hand_qty", DoubleType(), required=False),
    ),
}


def _truthy(val: str | None) -> bool:
    return (val or "").lower() in {"1", "true", "yes", "y"}


def _reset_catalog_db() -> None:
    props = catalog_properties()
    uri = props["uri"]
    assert uri.startswith("sqlite:///")
    path = Path(uri.replace("sqlite:///", "", 1))
    if path.exists():
        path.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)


def _drop_existing(cat: SqlCatalog, namespace: str = "mart") -> None:
    ensure_namespace(cat, namespace)
    for ident in list(cat.list_tables(namespace)):
        name = ident[1] if isinstance(ident, tuple) else ident[-1]
        cat.drop_table(f"{namespace}.{name}")


def _align(arrow: pa.Table, schema: Schema) -> pa.Table:
    cols = []
    for field in schema.fields:
        col = arrow.column(field.name)
        # DuckDB often returns TIMESTAMP for DATE arith; Iceberg expects date32
        if isinstance(field.field_type, DateType) and not pa.types.is_date(col.type):
            col = col.cast(pa.date32())
        cols.append(col)
    return pa.table({f.name: cols[i] for i, f in enumerate(schema.fields)})


def _write_tables(cat: SqlCatalog, tables: dict[str, pa.Table], namespace: str = "mart") -> None:
    ensure_namespace(cat, namespace)
    for name, arrow in tables.items():
        schema = SCHEMAS[name]
        aligned = _align(arrow, schema)
        tbl = cat.create_table(f"{namespace}.{name}", schema=schema)
        n = aligned.num_rows
        if n <= APPEND_BATCH:
            tbl.append(aligned)
        else:
            for start in range(0, n, APPEND_BATCH):
                chunk = aligned.slice(start, min(APPEND_BATCH, n - start))
                tbl.append(chunk)
                print(f"    … {name} appended {min(start + APPEND_BATCH, n):,}/{n:,}")
        print(f"  wrote {namespace}.{name}: {n:,} rows")


def _copy_seed_sidecars() -> None:
    dest = ROOT / "warehouse" / ".seed_state"
    dest.mkdir(parents=True, exist_ok=True)
    for fname in ("glossary.json", "write_allow_list.json"):
        src = SEED_DATA / fname
        shutil.copy2(src, dest / fname)
    (dest / "scale.txt").write_text(
        os.environ.get("SEED_SCALE_LABEL", "tiny") + "\n", encoding="utf-8"
    )
    print(f"  sidecars → {dest}")


def seed_tiny() -> None:
    print("seeding TINY mart (deterministic E1–E8 pack)")
    os.environ["SEED_SCALE_LABEL"] = "tiny"
    _reset_catalog_db()
    cat = SqlCatalog("otf", **catalog_properties())
    _drop_existing(cat)
    _write_tables(cat, build_tiny_tables())
    _copy_seed_sidecars()


def seed_tpcds_sf(scale: int) -> None:
    """Try real TPC-DS dsdgen; fall back to SF1-scale synthetic generator."""
    os.environ["SEED_SCALE_LABEL"] = f"sf{scale}"
    _reset_catalog_db()
    cat = SqlCatalog("otf", **catalog_properties())
    _drop_existing(cat)

    tables: dict[str, pa.Table] | None = None
    try:
        from warehouse.tpcds_mart import build_sf_tables

        print(f"seeding TPC-DS SF{scale} via dsdgen …")
        tables = build_sf_tables(scale)
        # Real dsdgen data has no fingerprints; a distinct label keeps golden-check honest.
        os.environ["SEED_SCALE_LABEL"] = f"sf{scale}-dsdgen"
    except Exception as exc:  # noqa: BLE001
        print(f"  TPC-DS dsdgen unavailable ({exc})", file=sys.stderr)
        print("  falling back to SF1-scale synthetic mart (TPC-DS volumes)", file=sys.stderr)
        tables = build_sf1_scale_tables()

    _write_tables(cat, tables)
    _copy_seed_sidecars()


def main() -> int:
    tiny = _truthy(os.environ.get("TPC_DS_TINY", "true"))
    scale = int(os.environ.get("TPC_DS_SCALE", "1"))
    if tiny:
        seed_tiny()
    else:
        seed_tpcds_sf(scale)
    print("seed complete")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
