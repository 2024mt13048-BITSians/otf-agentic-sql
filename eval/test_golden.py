"""Golden SQL gates — run against seeded Iceberg mart via DuckDB (no LLM)."""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pytest

from eval.fingerprint import SCENARIOS, expected_for, fingerprint, matches, seeded_scale
from services.catalog import iceberg_catalog as cat
from services.execution.duckdb_mart import connect_mart

GOLDEN = Path(__file__).resolve().parent / "golden"
READ_IDS = SCENARIOS


@pytest.fixture(scope="module")
def con():
    tables = cat.list_tables("mart")
    if not tables:
        pytest.skip("mart not seeded — run `make seed` first")
    return connect_mart()


@pytest.fixture(scope="module")
def expected():
    scale = seeded_scale()
    exp = expected_for(scale)
    if exp is None:
        pytest.fail(
            f"mart is seeded but there are no golden fingerprints for scale {scale!r} "
            "(warehouse/.seed_state/scale.txt) — run `make golden-fingerprints`"
        )
    return exp


def _sql(name: str) -> str:
    return (GOLDEN / f"{name}.sql").read_text(encoding="utf-8")


@pytest.mark.parametrize("scenario", READ_IDS)
def test_golden_read_runs(con, scenario: str) -> None:
    rows = con.execute(_sql(scenario)).fetchall()
    assert rows, f"{scenario} returned no rows"


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_golden_matches_scale_fingerprint(con, expected, scenario: str) -> None:
    actual = fingerprint(con.execute(_sql(scenario)).fetchall())
    exp = expected[scenario]
    assert matches(actual, exp), (
        f"{scenario} at scale {seeded_scale()}: got {actual['rowcount']} rows, "
        f"first_row={actual['first_row']}; expected {exp['rowcount']} rows, sample_row={exp['sample_row']}"
    )


def test_e5_no_inflated_inventory(con) -> None:
    """As-of day only — decoy 10x inventory on 2001-11-01 must not dominate."""
    rows = dict(con.execute(_sql("e5")).fetchall())
    assert "East" in rows
    # As-of-only East WOS is ~17; including Nov 1 10x decoy in AVG pushes it well above 40
    assert rows["East"] is not None and rows["East"] < 40


def test_e8_preview_finds_draft(con) -> None:
    _ensure_promo_17_draft()
    con2 = connect_mart()
    rows = con2.execute(_sql("e8_preview")).fetchall()
    assert len(rows) == 1
    assert rows[0][0] == 17
    assert rows[0][2] == "draft"


def _ensure_promo_17_draft() -> None:
    iceberg = cat.load_catalog().load_table("mart.dim_promotion")
    scan = iceberg.scan().to_arrow()
    rows = scan.to_pylist()
    for r in rows:
        if r["promo_id"] == 17:
            r["status"] = "draft"
    iceberg.overwrite(pa.Table.from_pylist(rows, schema=scan.schema))


def test_e8_update_shape_and_apply() -> None:
    """Apply keyed draft→approved via Iceberg overwrite (Phase 3 will gate this)."""
    tables = cat.list_tables("mart")
    if not tables:
        pytest.skip("mart not seeded")
    _ensure_promo_17_draft()
    preview = connect_mart().execute(_sql("e8_preview")).fetchall()
    assert preview

    iceberg = cat.load_catalog().load_table("mart.dim_promotion")
    scan = iceberg.scan().to_arrow()
    # rebuild with status flip for promo_id 17
    rows = scan.to_pylist()
    changed = False
    for r in rows:
        if r["promo_id"] == 17 and r["status"] == "draft":
            r["status"] = "approved"
            changed = True
    assert changed
    new_tbl = pa.Table.from_pylist(rows, schema=scan.schema)
    iceberg.overwrite(new_tbl)

    con2 = connect_mart()
    status = con2.execute(
        "SELECT status FROM mart.dim_promotion WHERE promo_id = 17"
    ).fetchone()[0]
    assert status == "approved"

    # restore draft for idempotent re-runs
    _ensure_promo_17_draft()
