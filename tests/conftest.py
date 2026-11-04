"""Shared fixtures — keep the demo warehouse at its seed for promos 17 and 11."""

from __future__ import annotations

import pytest

SEED_PROMOS = {
    17: {"promo_name": "Winter Clearance", "status": "draft", "owner": "steward", "mechanic": "markdown"},
    11: {"owner": "marketing"},
}


def reset_promos() -> None:
    """Overwrite promo 17 (draft, owner steward) and promo 11 (owner marketing) if they drifted."""
    import pyarrow as pa

    from services.catalog.iceberg_catalog import load_catalog

    table = load_catalog().load_table("mart.dim_promotion")
    scan = table.scan().to_arrow()
    rows = scan.to_pylist()
    changed = False
    for row in rows:
        for col, value in SEED_PROMOS.get(row["promo_id"], {}).items():
            if row[col] != value:
                row[col] = value
                changed = True
    if changed:
        table.overwrite(pa.Table.from_pylist(rows, schema=scan.schema))


@pytest.fixture
def seed_promos():
    """Reset before the test and, whatever happens, after it."""
    reset_promos()
    try:
        yield
    finally:
        reset_promos()
