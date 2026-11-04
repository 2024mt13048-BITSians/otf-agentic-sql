"""Phase 6b — lazy mart scans, serialized writes, metrics, demo reset, glossary validation."""

from __future__ import annotations

import os
import threading

import pytest
from fastapi.testclient import TestClient

os.environ["MOCK_LLM"] = "1"
os.environ.setdefault("LLM_PROVIDER", "mock")

from services.control_api.main import app  # noqa: E402
from services.control_store.migrate import apply_migrations  # noqa: E402
from services.control_store.seed_control import seed_control  # noqa: E402
from services.policy.sql_policy import mart_tables  # noqa: E402


@pytest.fixture(scope="module")
def client():
    try:
        apply_migrations()
        seed_control("demo")
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"postgres: {exc}")
    return TestClient(app)


@pytest.mark.parametrize(
    ("sql", "tables"),
    [
        ("SELECT 1 FROM mart.dim_item", {"dim_item"}),
        (
            "WITH x AS (SELECT * FROM mart.dim_store) SELECT * FROM x JOIN mart.dim_date d ON true",
            {"dim_store", "dim_date"},
        ),
        ("EXPLAIN SELECT count(*) FROM mart.fact_inventory", {"fact_inventory"}),
        ("SELECT (SELECT max(promo_id) FROM mart.dim_promotion)", {"dim_promotion"}),
    ],
)
def test_mart_tables_finds_every_scan(sql: str, tables: set[str]) -> None:
    assert mart_tables(sql) == tables


def test_connect_mart_registers_only_requested_tables() -> None:
    from services.execution.duckdb_mart import connect_mart

    con = connect_mart({"dim_store"})
    try:
        views = {r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'mart'"
        ).fetchall()}
    finally:
        con.close()
    assert views == {"dim_store"}


def test_concurrent_confirms_of_one_preview_apply_once(seed_promos) -> None:
    from services.control_store.db import connect
    from services.control_store.repo import list_allow_list
    from services.execution.duckdb_exec import WriteConflict, apply_write_plan, dry_run_write
    from services.policy.write_policy import check_write

    with connect() as conn:
        allow = list_allow_list(conn, "demo")
    plan = check_write(
        "UPDATE mart.dim_promotion SET owner = 'race' WHERE promo_id = 17",
        allow_list=allow,
        tenant_id="demo",
    )
    expected = dry_run_write(plan).preview_hash
    outcomes: list[str] = []
    barrier = threading.Barrier(2)

    def confirm() -> None:
        barrier.wait()
        try:
            apply_write_plan(plan, expected_preview_hash=expected)
            outcomes.append("committed")
        except WriteConflict as exc:
            outcomes.append(exc.code)

    threads = [threading.Thread(target=confirm) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(outcomes) == ["STALE_PREVIEW", "committed"]


def test_metrics_endpoint_counts_turns_and_writes(client, seed_promos) -> None:
    from eval.conversations import new_session, send

    sid = new_session(client, "steward")
    preview = send(client, sid, "Approve the Winter Clearance markdown").first("preview")
    assert client.post(f"/v1/sessions/{sid}/confirm", json={"confirm_token": preview["confirm_token"]}).status_code == 200
    reuse = client.post(f"/v1/sessions/{sid}/confirm", json={"confirm_token": preview["confirm_token"]})
    assert reuse.status_code == 409
    send(client, new_session(client, "analyst"), "Which categories hurt margin in fiscal Q3 2001?")

    text = client.get("/v1/metrics").text
    assert 'otf_turn_stage_seconds_count{stage="llm",tenant_id="demo"}' in text
    assert 'otf_sql_outcome_total{outcome="ok"}' in text
    assert 'otf_write_total{kind="write",result="committed"}' in text
    assert 'otf_write_total{kind="write",result="token_invalid"}' in text
    assert preview["confirm_token"] not in text and "SELECT" not in text


def test_demo_reset_returns_promotions_to_seed(client, seed_promos) -> None:
    from eval.conversations import new_session, send
    from services.execution.duckdb_exec import execute_read
    from warehouse.demo_reset import demo_reset, seed_snapshot_id

    sid = new_session(client, "steward")
    preview = send(client, sid, "Assign Winter Clearance to Merch").first("preview")
    assert client.post(f"/v1/sessions/{sid}/confirm", json={"confirm_token": preview["confirm_token"]}).status_code == 200
    assert execute_read("SELECT owner FROM mart.dim_promotion WHERE promo_id = 17").rows[0][0] == "Merch"

    result = demo_reset()
    assert result["changed"] == "yes" and result["to"] == str(seed_snapshot_id())
    assert execute_read("SELECT owner FROM mart.dim_promotion WHERE promo_id = 17").rows[0][0] == "steward"
    assert demo_reset()["changed"] == "no"


def test_glossary_put_accepts_and_normalizes_a_clean_fragment(client) -> None:
    from services.control_store.db import connect
    from services.control_store.repo import list_glossary

    body = {"term": "units", "definition": "units sold", "sql_fragment": "sum( quantity )"}
    try:
        r = client.put("/v1/glossary/terms/units?tenant_id=t6b", json=body, headers={"X-Role": "owner"})
        assert r.status_code == 200, r.text
        with connect() as conn:
            stored = list_glossary(conn, "t6b")
        assert stored[0]["sql_fragment"] == "SUM(quantity)"
    finally:
        with connect() as conn:
            conn.execute("DELETE FROM glossary_terms WHERE tenant_id = 't6b'")
            conn.commit()


def test_semantic_hits_carry_the_live_catalog_version(client) -> None:
    from services.catalog.iceberg_catalog import current_version
    from services.semantic.index import search_semantics

    hits = search_semantics("gross margin", tenant_id="demo")
    assert hits and {h["catalog_version"] for h in hits} == {current_version()}
