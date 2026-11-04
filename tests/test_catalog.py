"""Catalog contract tests (Phase 1)."""

from __future__ import annotations

import pytest

from services.catalog import iceberg_catalog as cat


@pytest.fixture(scope="module")
def seeded():
    tables = cat.list_tables("mart")
    if not tables:
        pytest.skip("mart not seeded — run `make seed` first")
    return tables


def test_list_tables_has_mart(seeded) -> None:
    names = {t.name for t in seeded}
    assert "mart.fact_store_sales" in names
    assert "mart.dim_promotion" in names
    assert "mart.fact_inventory" in names


def test_describe_matches_dictionary_columns(seeded) -> None:
    desc = cat.describe_table("mart.fact_store_sales")
    cols = {c["name"] for c in desc["schema"]}
    for required in (
        "sale_date",
        "store_id",
        "item_id",
        "net_paid",
        "cost",
        "channel",
    ):
        assert required in cols


def test_snapshots_exist_after_seed(seeded) -> None:
    snaps = cat.snapshots("mart.dim_promotion")
    assert snaps
    assert snaps[-1]["snapshot_id"] is not None
