"""`make demo-reset` — roll `mart.dim_promotion` back to its seed snapshot.

Fast reset between demo runs: one Iceberg snapshot-pointer move, no data rewrite. Later
snapshots stay in the table history, so audited snapshot ids remain resolvable. A full
`make seed` / `make seed-sf1` is still the hard reset.
"""

from __future__ import annotations

import sys

from services.catalog.iceberg_catalog import load_catalog
from services.execution.duckdb_exec import rollback_table

TABLE = "dim_promotion"


def seed_snapshot_id(table_name: str = TABLE) -> int | None:
    """The table's first snapshot — the one `warehouse.seed` wrote."""
    table = load_catalog().load_table(f"mart.{table_name}")
    snaps = sorted(table.snapshots(), key=lambda s: (s.timestamp_ms, s.sequence_number or 0))
    return snaps[0].snapshot_id if snaps else None


def demo_reset(table_name: str = TABLE) -> dict[str, str | None]:
    table = load_catalog().load_table(f"mart.{table_name}")
    current = table.current_snapshot()
    current_id = str(current.snapshot_id) if current else None
    seed = seed_snapshot_id(table_name)
    if seed is None:
        raise RuntimeError(f"mart.{table_name} has no snapshots — run `make seed` first")
    if current_id == str(seed):
        return {"table": table_name, "from": current_id, "to": current_id, "changed": "no"}
    new_id = rollback_table(table_name, str(seed), expected_current=current_id)
    return {"table": table_name, "from": current_id, "to": new_id, "changed": "yes"}


def main() -> int:
    try:
        result = demo_reset()
    except Exception as exc:  # noqa: BLE001
        print(f"demo-reset: FAILED — {exc}", file=sys.stderr)
        return 1
    if result["changed"] == "no":
        print(f"demo-reset: mart.{result['table']} already at seed snapshot {result['to']}")
    else:
        print(f"demo-reset: mart.{result['table']} {result['from']} → seed snapshot {result['to']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
