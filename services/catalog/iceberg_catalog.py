"""Iceberg catalog connector — list / describe / snapshots (Phase 1)."""

from __future__ import annotations

import hashlib
import json
import os
import threading
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from pyiceberg.catalog.sql import SqlCatalog
from pyiceberg.exceptions import NoSuchTableError

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CATALOG_DB = ROOT / "warehouse" / ".catalog" / "catalog.db"


@dataclass
class TableCard:
    name: str
    owner: str
    tags: list[str]
    description: str


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


def catalog_properties() -> dict[str, str]:
    db = Path(_env("ICEBERG_CATALOG_DB", str(DEFAULT_CATALOG_DB)))
    db.parent.mkdir(parents=True, exist_ok=True)
    warehouse = _env("ICEBERG_WAREHOUSE", "s3://warehouse/mart")
    endpoint = _env("MINIO_ENDPOINT", "http://127.0.0.1:9000").rstrip("/")
    return {
        "uri": f"sqlite:///{db}",
        "warehouse": warehouse,
        "s3.endpoint": endpoint,
        "s3.access-key-id": _env("MINIO_ACCESS_KEY", "minioadmin"),
        "s3.secret-access-key": _env("MINIO_SECRET_KEY", "minioadmin_change_me"),
        "s3.path-style-access": "true",
        "s3.region": "us-east-1",
    }


def load_catalog(name: str = "otf") -> SqlCatalog:
    return SqlCatalog(name, **catalog_properties())


def ensure_namespace(cat: SqlCatalog, namespace: str = "mart") -> None:
    try:
        cat.create_namespace(namespace)
    except Exception:
        # already exists
        pass


def list_tables(namespace: str = "mart") -> list[TableCard]:
    cat = load_catalog()
    ensure_namespace(cat, namespace)
    out: list[TableCard] = []
    for ident in cat.list_tables(namespace):
        # ident is (namespace, table) or TableIdentifier
        tbl_name = ident[1] if isinstance(ident, tuple) else ident[-1]
        out.append(
            TableCard(
                name=f"{namespace}.{tbl_name}",
                owner="data-owner",
                tags=["retail", "iceberg"],
                description=f"Iceberg table {tbl_name}",
            )
        )
    return sorted(out, key=lambda t: t.name)


def describe_table(full_name: str) -> dict[str, Any]:
    namespace, table = _split(full_name)
    cat = load_catalog()
    try:
        tbl = cat.load_table(f"{namespace}.{table}")
    except NoSuchTableError as exc:
        raise KeyError(full_name) from exc
    schema = [
        {"name": f.name, "type": str(f.field_type), "required": f.required}
        for f in tbl.schema().fields
    ]
    return {
        "name": full_name,
        "schema": schema,
        "partition_spec": str(tbl.spec()),
        "location": tbl.location(),
        "current_snapshot_id": (
            tbl.current_snapshot().snapshot_id if tbl.current_snapshot() else None
        ),
        "properties": dict(tbl.properties),
    }


def snapshots(full_name: str) -> list[dict[str, Any]]:
    namespace, table = _split(full_name)
    cat = load_catalog()
    tbl = cat.load_table(f"{namespace}.{table}")
    rows: list[dict[str, Any]] = []
    for snap in tbl.snapshots():
        rows.append(
            {
                "snapshot_id": snap.snapshot_id,
                "parent_id": snap.parent_snapshot_id,
                "timestamp_ms": snap.timestamp_ms,
                "operation": snap.summary.get("operation") if snap.summary else None,
            }
        )
    return rows


def _split(full_name: str) -> tuple[str, str]:
    if "." not in full_name:
        return "mart", full_name
    ns, name = full_name.split(".", 1)
    return ns, name


def list_tables_dicts(namespace: str = "mart") -> list[dict[str, Any]]:
    return [asdict(t) for t in list_tables(namespace)]


# (namespace) -> (version, {table: {column: iceberg type}})
_SCHEMA_CACHE: dict[str, tuple[str, dict[str, dict[str, str]]]] = {}
_SCHEMA_LOCK = threading.Lock()


def _load_schemas(namespace: str) -> dict[str, dict[str, str]]:
    cat = load_catalog()
    out: dict[str, dict[str, str]] = {}
    for card in list_tables(namespace):
        short = card.name.split(".", 1)[1]
        out[short] = {f.name: str(f.field_type) for f in cat.load_table(card.name).schema().fields}
    return out


def _version_of(schemas: dict[str, dict[str, str]]) -> str:
    canonical = json.dumps(
        sorted((t, sorted(cols.items())) for t, cols in schemas.items()), separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


def current_version(namespace: str = "mart") -> str:
    """Short hash over the sorted (table, schema fields). Data writes do not change it."""
    schemas = _load_schemas(namespace)
    version = _version_of(schemas)
    with _SCHEMA_LOCK:
        _SCHEMA_CACHE[namespace] = (version, schemas)
    return version


def _cached(namespace: str) -> tuple[str, dict[str, dict[str, str]]]:
    with _SCHEMA_LOCK:
        cached = _SCHEMA_CACHE.get(namespace)
    if cached is None:
        current_version(namespace)
        with _SCHEMA_LOCK:
            cached = _SCHEMA_CACHE[namespace]
    return cached


def schema_map(namespace: str = "mart") -> dict[str, dict[str, str]]:
    """Cached {table: {column: type}}; refreshed by every `current_version()` call."""
    return _cached(namespace)[1]


def cached_version(namespace: str = "mart") -> str:
    """Last version seen by `current_version()` (computed once if never seen)."""
    return _cached(namespace)[0]
