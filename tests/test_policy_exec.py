"""Policy + executor tests (no LLM)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import duckdb
import pytest

from services.control_store.db import connect
from services.control_store.migrate import apply_migrations
from services.control_store.repo import list_allow_list
from services.control_store.seed_control import seed_control
from services.execution import duckdb_exec as ex
from services.policy.sql_policy import PolicyDenied, check_read_or_explain
from services.policy.write_policy import check_write

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "eval" / "golden"
SIDECAR_ALLOW_LIST = json.loads(
    (ROOT / "warehouse" / "seed_data" / "write_allow_list.json").read_text(encoding="utf-8")
)
E8_UPDATE = "UPDATE mart.dim_promotion SET status = 'approved' WHERE "


@pytest.fixture(scope="module")
def allow_list():
    os.environ.setdefault(
        "POSTGRES_DSN",
        "postgresql://otf:otf_dev_change_me@127.0.0.1:5432/otf_control",
    )
    try:
        apply_migrations()
        seed_control("demo")
        with connect() as conn:
            return list_allow_list(conn, "demo")
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"Postgres unavailable: {exc}")


def test_select_gets_limit_injected() -> None:
    r = check_read_or_explain("SELECT category FROM mart.dim_item")
    assert "LIMIT" in r.sql.upper()


def test_deny_drop() -> None:
    with pytest.raises(PolicyDenied) as ei:
        check_read_or_explain("DROP TABLE mart.dim_item")
    assert ei.value.code == "DDL_OR_FORBIDDEN"


def test_deny_sum_on_hand() -> None:
    with pytest.raises(PolicyDenied) as ei:
        check_read_or_explain(
            "SELECT SUM(on_hand_qty) FROM mart.fact_inventory"
        )
    assert ei.value.code == "SEMI_ADDITIVE_SUM"


def test_deny_unbounded_update(allow_list) -> None:
    with pytest.raises(PolicyDenied):
        check_write(
            "UPDATE mart.dim_promotion SET status = 'approved'",
            allow_list=allow_list,
        )


def test_deny_wrong_transition(allow_list) -> None:
    with pytest.raises(PolicyDenied):
        check_write(
            "UPDATE mart.dim_promotion SET status = 'ended' WHERE promo_id = 17 AND status = 'draft'",
            allow_list=allow_list,
        )


def test_allow_e8_shaped_update(allow_list) -> None:
    plan = check_write(
        (GOLDEN / "e8.sql").read_text(encoding="utf-8"),
        allow_list=allow_list,
    )
    assert plan.table_name == "dim_promotion"
    assert plan.key_value == 17
    assert plan.filters == {"promo_id": 17, "status": "draft"}
    assert plan.assignments == {"status": "approved"}


@pytest.mark.parametrize("name", ["e1", "e2", "e3", "e4", "e5", "e6", "e7", "e8_preview"])
def test_goldens_pass_read_policy(name: str) -> None:
    check_read_or_explain((GOLDEN / f"{name}.sql").read_text(encoding="utf-8"))


def test_sidecar_allow_list_accepts_e8_and_owner() -> None:
    plan = check_write((GOLDEN / "e8.sql").read_text(encoding="utf-8"), allow_list=SIDECAR_ALLOW_LIST)
    assert plan.filters == {"promo_id": 17, "status": "draft"}
    owner = check_write(
        "UPDATE mart.dim_promotion SET owner = 'merch-team' WHERE promo_id = 17",
        allow_list=SIDECAR_ALLOW_LIST,
    )
    assert owner.assignments == {"owner": "merch-team"}
    assert owner.filters == {"promo_id": 17}


@pytest.mark.parametrize(
    "sql",
    [
        E8_UPDATE + "NOT promo_id = 17 AND status = 'draft'",
        E8_UPDATE + "promo_id = 17 OR status = 'draft'",
        E8_UPDATE + "(promo_id = 17 OR promo_id = 18) AND status = 'draft'",
        E8_UPDATE + "promo_id IN (17, 18) AND status = 'draft'",
        E8_UPDATE + "promo_id > 0 AND status = 'draft'",
        E8_UPDATE + "promo_id = 17 AND promo_id = 18 AND status = 'draft'",
        E8_UPDATE + "promo_id = '17' AND status = 'draft'",
        E8_UPDATE + "promo_id = 17 AND status = 'draft' AND owner = 'x'",
        E8_UPDATE + "promo_id = (SELECT 17) AND status = 'draft'",
        E8_UPDATE + "promo_id = 17",
        E8_UPDATE + "TRUE",
        "UPDATE mart.dim_promotion SET status = 'approved' FROM mart.dim_item "
        "WHERE promo_id = 17 AND status = 'draft'",
        "WITH x AS (SELECT 1) " + E8_UPDATE + "promo_id = 17 AND status = 'draft'",
        E8_UPDATE + "promo_id = 17 AND status = 'draft' RETURNING *",
        "UPDATE mart.dim_promotion AS p SET status = 'approved' "
        "WHERE p.promo_id = 17 AND p.status = 'draft'",
        "UPDATE raw.dim_promotion SET status = 'approved' WHERE promo_id = 17 AND status = 'draft'",
        "UPDATE mart.dim_item SET category = 'x' WHERE item_id = 1",
        "UPDATE mart.dim_promotion SET status = lower('APPROVED') "
        "WHERE promo_id = 17 AND status = 'draft'",
        "UPDATE mart.dim_promotion SET owner = owner || 'x' WHERE promo_id = 17",
        "UPDATE mart.dim_promotion SET status = 'approved', status = 'approved' "
        "WHERE promo_id = 17 AND status = 'draft'",
        "UPDATE mart.dim_promotion SET mechanic = 'markdown' WHERE promo_id = 17",
    ],
)
def test_deny_write_bypasses(sql: str) -> None:
    with pytest.raises(PolicyDenied) as ei:
        check_write(sql, allow_list=SIDECAR_ALLOW_LIST)
    assert ei.value.code in {"WRITE_DENIED", "SQL_PARSE_ERROR"}


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM read_csv('/etc/passwd')",
        "SELECT * FROM '/etc/passwd'",
        "SELECT * FROM read_parquet('s3://warehouse/mart/x.parquet')",
        "SELECT * FROM glob('*')",
        "SELECT * FROM mart.dim_item JOIN read_text('/etc/hosts') ON TRUE",
        "SELECT * FROM dim_item",
        "SELECT * FROM _arrow_dim_item",
        "SELECT * FROM main.dim_item",
        "SELECT * FROM memory.mart.dim_item",
        "SELECT * FROM (SELECT * FROM read_csv('/etc/passwd'))",
        "SELECT count(*) FROM (WITH duckdb_tables AS (SELECT 1) SELECT 1), duckdb_tables",
    ],
)
def test_deny_non_mart_table_sources(sql: str) -> None:
    with pytest.raises(PolicyDenied) as ei:
        check_read_or_explain(sql)
    assert ei.value.code in {"DDL_OR_FORBIDDEN", "SQL_PARSE_ERROR"}


def test_cte_names_allowed_as_tables() -> None:
    check_read_or_explain("WITH x AS (SELECT item_id FROM mart.dim_item) SELECT * FROM x")


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT SUM(on_hand_qty * 1) FROM mart.fact_inventory",
        "SELECT SUM(CAST(on_hand_qty AS BIGINT)) FROM mart.fact_inventory",
        "SELECT SUM(f.on_hand_qty) FROM mart.fact_inventory f",
        "SELECT fsum(on_hand_qty) FROM mart.fact_inventory",
        "SELECT SUM(on_hand_qty) OVER () FROM mart.fact_inventory",
        "WITH t AS (SELECT on_hand_qty AS q FROM mart.fact_inventory) SELECT SUM(q) FROM t",
        "WITH t(q) AS (SELECT on_hand_qty FROM mart.fact_inventory) SELECT SUM(q) FROM t",
        "SELECT SUM(q) FROM (SELECT on_hand_qty + 0 AS q FROM mart.fact_inventory)",
        "SELECT SUM(q) FROM (SELECT * RENAME (on_hand_qty AS q) FROM mart.fact_inventory)",
        "SELECT SUM(COLUMNS('on_hand.*')) FROM mart.fact_inventory",
        "SELECT SUM(v) FROM mart.fact_inventory AS t(a, b, v)",
        "SELECT SUM(q) FROM (SELECT * FROM mart.fact_inventory) AS t(a, b, q)",
        "SELECT array_sum(list(on_hand_qty)) FROM mart.fact_inventory",
        "SELECT list_aggregate(list(on_hand_qty), 'sum') FROM mart.fact_inventory",
        "EXPLAIN SELECT SUM(on_hand_qty) FROM mart.fact_inventory",
    ],
)
def test_deny_semi_additive_bypasses(sql: str) -> None:
    with pytest.raises(PolicyDenied) as ei:
        check_read_or_explain(sql)
    assert ei.value.code == "SEMI_ADDITIVE_SUM"


def test_comment_mentioning_sum_is_not_denied() -> None:
    check_read_or_explain(
        "-- never SUM(on_hand_qty) across days\n"
        "SELECT AVG(on_hand_qty) FROM mart.fact_inventory WHERE inv_date = DATE '2001-12-01'"
    )


def test_read_timeout_interrupts(monkeypatch) -> None:
    monkeypatch.setenv("READ_TIMEOUT_SEC", "1")
    con = duckdb.connect(database=":memory:")
    with pytest.raises(PolicyDenied) as ei:
        ex._run_with_timeout(con, "SELECT SUM(i * i) FROM range(100000000000) t(i)")
    assert ei.value.code == "EXEC_TIMEOUT"


def test_execute_read_process_exits_cleanly() -> None:
    import subprocess
    import sys

    code = (
        "from services.execution.duckdb_exec import execute_read\n"
        "def f():\n"
        "    return execute_read('SELECT promo_id FROM mart.dim_promotion WHERE promo_id = 17').rows\n"
        "print(f())\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120
    )
    assert proc.returncode == 0, proc.stderr[-500:]


def test_mart_connection_blocks_external_access() -> None:
    from services.execution.duckdb_mart import connect_mart

    con = connect_mart()
    assert con.execute("SELECT count(*) FROM mart.dim_promotion").fetchone()[0] > 0
    with pytest.raises(duckdb.Error):
        con.execute("SELECT * FROM read_text('/etc/hostname')").fetchall()
    with pytest.raises(duckdb.Error):
        con.execute("SET enable_external_access = true")


def test_write_matching_zero_rows_is_a_conflict(allow_list) -> None:
    with pytest.raises(ex.WriteConflict) as ei:
        ex.execute_write(
            E8_UPDATE + "promo_id = 999999 AND status = 'draft'",
            allow_list=allow_list,
        )
    assert ei.value.code == "WRITE_CONFLICT"


def test_executor_golden_e1() -> None:
    from eval.fingerprint import expected_for, fingerprint, matches, seeded_scale

    expected = expected_for(seeded_scale())
    if expected is None:
        pytest.fail("no golden fingerprints for the seeded scale — run `make golden-fingerprints`")
    sql = (GOLDEN / "e1.sql").read_text(encoding="utf-8")
    result = ex.execute_read(sql)
    assert result.rows
    assert matches(fingerprint(result.rows), expected["e1"])
    assert "LIMIT" in result.sql.upper()


def test_executor_e8_write_and_rollback(allow_list, seed_promos) -> None:
    preview = ex.execute_read((GOLDEN / "e8_preview.sql").read_text(encoding="utf-8"))
    assert preview.rows, "promo 17 should be draft after reset"

    wr = ex.execute_write(
        (GOLDEN / "e8.sql").read_text(encoding="utf-8"),
        allow_list=allow_list,
    )
    assert wr.rowcount == 1
    assert wr.before_snapshot_id
    assert wr.after_snapshot_id
    assert wr.before_snapshot_id != wr.after_snapshot_id
    assert wr.row_keys == {
        "key_column": "promo_id",
        "rows": [{"key": 17, "before": {"status": "draft"}, "after": {"status": "approved"}}],
    }

    status = ex.execute_read(
        "SELECT status FROM mart.dim_promotion WHERE promo_id = 17"
    )
    assert status.rows[0][0] == "approved"

    ex.rollback_table("dim_promotion", wr.before_snapshot_id, expected_current=wr.after_snapshot_id)
    status2 = ex.execute_read(
        "SELECT status FROM mart.dim_promotion WHERE promo_id = 17"
    )
    assert status2.rows[0][0] == "draft"


def test_rollback_with_wrong_expected_current_is_stale(seed_promos) -> None:
    from services.catalog.iceberg_catalog import load_catalog

    current = ex.current_snapshot_id("dim_promotion")
    assert current
    parent = load_catalog().load_table("mart.dim_promotion").current_snapshot().parent_snapshot_id
    target = str(parent) if parent else current
    with pytest.raises(ex.WriteConflict) as ei:
        ex.rollback_table("dim_promotion", target, expected_current="1")
    assert ei.value.code == "STALE_PREVIEW"
    assert ex.current_snapshot_id("dim_promotion") == current
