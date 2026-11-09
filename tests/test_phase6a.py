"""Phase 6a — honesty: write dry-run + token binding, restore via token, session state,
read audit + LIMIT cap, real propose_sql. Mock LLM only (Ollama may be stopped)."""

from __future__ import annotations

import json
import os
import re
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

os.environ["MOCK_LLM"] = "1"
os.environ.setdefault("LLM_PROVIDER", "mock")

from conftest import reset_promos  # noqa: E402
from services.agent import loop  # noqa: E402
from services.agent.tools.registry import dispatch, tool_schemas  # noqa: E402
from services.catalog.iceberg_catalog import current_version, load_catalog  # noqa: E402
from services.control_api.main import app  # noqa: E402
from services.control_store import audit, repo  # noqa: E402
from services.control_store.db import connect  # noqa: E402
from services.control_store.migrate import apply_migrations  # noqa: E402
from services.control_store.seed_control import seed_control  # noqa: E402
from services.execution.duckdb_exec import execute_read  # noqa: E402
from services.policy.sql_policy import check_read_or_explain  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
E1_Q = "Which categories hurt margin this fiscal quarter?"


@pytest.fixture(scope="module")
def client():
    try:
        apply_migrations()
        seed_control("demo")
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"postgres: {exc}")
    return TestClient(app)


def _session(client, user: str = "steward") -> str:
    return client.post("/v1/sessions", json={"tenant_id": "demo", "user_id": user}).json()[
        "session_id"
    ]


def _turn(client, sid: str, text: str) -> list[tuple[str, dict]]:
    with client.stream("POST", f"/v1/sessions/{sid}/turns", json={"text": text}) as r:
        assert r.status_code == 200
        body = "".join(r.iter_text())
    events = []
    for block in body.split("\n\n"):
        lines = block.strip().splitlines()
        if len(lines) >= 2 and lines[0].startswith("event:"):
            events.append((lines[0][6:].strip(), json.loads(lines[1][5:].strip())))
    return events


def _one(events: list[tuple[str, dict]], name: str) -> dict:
    found = [d for e, d in events if e == name]
    assert len(found) == 1, f"expected one {name}: {events}"
    return found[0]


def _names(events) -> list[str]:
    return [e for e, _ in events]


def _ctx(sid: str, user: str = "steward") -> dict:
    return {"tenant_id": "demo", "session_id": uuid.UUID(sid), "principal": user, "working_set": {}}


def _promo(pid: int) -> dict:
    r = execute_read(f"SELECT * FROM mart.dim_promotion WHERE promo_id = {pid}")
    return dict(zip(r.columns, r.rows[0], strict=True))


def _set_promo(pid: int, **values) -> None:
    """Simulate another writer changing a row behind the preview."""
    import pyarrow as pa

    table = load_catalog().load_table("mart.dim_promotion")
    scan = table.scan().to_arrow()
    rows = scan.to_pylist()
    for row in rows:
        if row["promo_id"] == pid:
            row.update(values)
    table.overwrite(pa.Table.from_pylist(rows, schema=scan.schema))


def _approve(client, sid: str) -> dict:
    preview = _one(_turn(client, sid, "Approve the Winter Clearance markdown"), "preview")
    assert preview["kind"] == "write"
    return preview


# --- write path -------------------------------------------------------------------------


def test_approve_by_name_previews_promo_17(client, seed_promos) -> None:
    sid = _session(client)
    preview = _approve(client, sid)
    assert preview["rowcount"] == 1
    assert preview["confirm_token"]
    assert preview["preview_rows"][0][0] == 17
    assert "promo_id = 17" in preview["sql"]


def test_ambiguous_promo_clarifies_without_token(client, seed_promos) -> None:
    sid = _session(client)
    events = _turn(client, sid, "Approve the winter promo")
    assert "preview" not in _names(events)
    clarify = _one(events, "clarify")
    choices = " ".join(clarify["questions"][0]["choices"])
    assert "11" in choices and "17" in choices
    with connect() as conn:
        n = conn.execute(
            "SELECT count(*) AS n FROM confirm_tokens WHERE session_id = %s", (sid,)
        ).fetchone()["n"]
    assert n == 0


def test_not_a_draft_gets_no_token(client, seed_promos) -> None:
    sid = _session(client)
    events = _turn(client, sid, "Approve promo 11")
    assert "preview" not in _names(events)
    assert "draft→approved" in _one(events, "text")["delta"]


def test_placeholder_promo_id_zero_resolves_from_intent(client, seed_promos) -> None:
    sid = _session(client)
    result = dispatch(
        "propose_write",
        {"intent": "Approve the Winter Clearance markdown", "action": "approve", "promo_id": 0},
        _ctx(sid),
    )
    assert result["promo_id"] == 17
    assert result["confirm_token"]


def test_over_row_cap_is_denied(client, seed_promos, monkeypatch) -> None:
    sid = _session(client)
    monkeypatch.setenv("WRITE_MAX_ROWS", "0")
    result = dispatch("propose_write", {"intent": "Approve the Winter Clearance markdown"}, _ctx(sid))
    assert result["error"] == "WRITE_DENIED"
    assert "confirm_token" not in result


def test_cross_session_confirm_is_403_and_token_stays_valid(client, seed_promos) -> None:
    sid_a, sid_b = _session(client), _session(client, "intruder")
    token = _approve(client, sid_a)["confirm_token"]
    stolen = client.post(f"/v1/sessions/{sid_b}/confirm", json={"confirm_token": token})
    assert stolen.status_code == 403
    assert stolen.json()["detail"]["code"] == "TOKEN_BINDING"
    assert _promo(17)["status"] == "draft"
    ok = client.post(f"/v1/sessions/{sid_a}/confirm", json={"confirm_token": token})
    assert ok.status_code == 200, ok.text


def test_restore_token_cannot_confirm_a_write(client, seed_promos) -> None:
    sid = _session(client)
    token = _approve(client, sid)["confirm_token"]
    assert client.post(f"/v1/sessions/{sid}/confirm", json={"confirm_token": token}).status_code == 200
    restore_token = _one(_turn(client, sid, "Undo that"), "preview")["confirm_token"]
    r = client.post(f"/v1/sessions/{sid}/confirm", json={"confirm_token": restore_token})
    assert r.status_code == 403


def test_stale_preimage_is_409_and_nothing_written(client, seed_promos) -> None:
    sid = _session(client)
    token = _approve(client, sid)["confirm_token"]
    _set_promo(17, owner="someone-else")
    r = client.post(f"/v1/sessions/{sid}/confirm", json={"confirm_token": token})
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "STALE_PREVIEW"
    assert _promo(17)["status"] == "draft"


def test_zero_rows_at_commit_is_conflict_not_committed(client, seed_promos) -> None:
    sid = _session(client)
    token = _approve(client, sid)["confirm_token"]
    _set_promo(17, status="approved")
    r = client.post(f"/v1/sessions/{sid}/confirm", json={"confirm_token": token})
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "WRITE_CONFLICT"
    with connect() as conn:
        assert audit.latest_write_for_session(conn, uuid.UUID(sid)) is None


def test_write_audit_has_snapshots_and_row_keys(client, seed_promos) -> None:
    sid = _session(client)
    token = _approve(client, sid)["confirm_token"]
    r = client.post(f"/v1/sessions/{sid}/confirm", json={"confirm_token": token})
    assert r.status_code == 200, r.text
    with connect() as conn:
        row = audit.latest_write_for_session(conn, uuid.UUID(sid))
    assert row["before_snapshot_id"] and row["after_snapshot_id"]
    assert row["before_snapshot_id"] != row["after_snapshot_id"]
    assert row["row_keys"] == {
        "key_column": "promo_id",
        "rows": [{"key": 17, "before": {"status": "draft"}, "after": {"status": "approved"}}],
    }
    assert row["llm_provider"] == "mock"


def test_raw_tokens_never_persisted_in_messages(client, seed_promos) -> None:
    sid = _session(client)
    token = _approve(client, sid)["confirm_token"]
    with connect() as conn:
        bodies = [json.dumps(m["body"]) for m in repo.list_messages(conn, uuid.UUID(sid))]
    assert not any(token in b for b in bodies)
    assert any("[token]" in b for b in bodies)


# --- restore --------------------------------------------------------------------------


def test_restore_without_token_is_400(client) -> None:
    sid = _session(client)
    r = client.post(f"/v1/sessions/{sid}/restore", json={})
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "TOKEN_REQUIRED"


def test_e8_approve_undo_restores_preimage_by_rollback(client, seed_promos) -> None:
    sid = _session(client)
    pre_image = _promo(17)
    token = _approve(client, sid)["confirm_token"]
    committed = client.post(f"/v1/sessions/{sid}/confirm", json={"confirm_token": token}).json()
    assert _promo(17)["status"] == "approved"

    preview = _one(_turn(client, sid, "Undo that"), "preview")
    assert preview["kind"] == "restore"
    assert preview["mode"] == "rollback"
    r = client.post(f"/v1/sessions/{sid}/restore", json={"confirm_token": preview["confirm_token"]})
    assert r.status_code == 200, r.text
    assert r.json()["mode"] == "rollback"
    assert r.json()["after_snapshot_id"] == committed["before_snapshot_id"]
    assert _promo(17) == pre_image

    with connect() as conn:
        restore_row = audit.restore_of(conn, committed["audit_id"])
    assert restore_row["kind"] == "restore"
    assert restore_row["row_keys"]["rows"][0]["after"] == {"status": "draft"}

    # Undo twice → nothing to restore, no token
    again = dispatch("restore_write", {}, _ctx(sid))
    assert again["error"] == "NOTHING_TO_RESTORE"
    assert "preview" not in _names(_turn(client, sid, "Undo that"))
    reuse = client.post(
        f"/v1/sessions/{sid}/restore", json={"confirm_token": preview["confirm_token"]}
    )
    assert reuse.status_code == 409


def test_undo_after_later_write_uses_inverse_and_keeps_it(client, seed_promos) -> None:
    sid_a, sid_b = _session(client), _session(client, "marketing-lead")
    token = _approve(client, sid_a)["confirm_token"]
    assert client.post(f"/v1/sessions/{sid_a}/confirm", json={"confirm_token": token}).status_code == 200

    later = dispatch(
        "propose_write",
        {"intent": "set owner of promo 11", "promo_id": 11, "action": "set_owner", "owner": "merch"},
        _ctx(sid_b, "marketing-lead"),
    )
    assert later["rowcount"] == 1, later
    r = client.post(f"/v1/sessions/{sid_b}/confirm", json={"confirm_token": later["confirm_token"]})
    assert r.status_code == 200, r.text

    preview = _one(_turn(client, sid_a, "Undo that"), "preview")
    assert preview["mode"] == "inverse"
    assert "status = 'draft'" in preview["sql"] and "status = 'approved'" in preview["sql"]
    r = client.post(f"/v1/sessions/{sid_a}/restore", json={"confirm_token": preview["confirm_token"]})
    assert r.status_code == 200, r.text
    assert r.json()["mode"] == "inverse"
    assert _promo(17)["status"] == "draft"
    assert _promo(11)["owner"] == "merch"


def test_restore_stale_preview_is_409(client, seed_promos) -> None:
    sid = _session(client)
    token = _approve(client, sid)["confirm_token"]
    assert client.post(f"/v1/sessions/{sid}/confirm", json={"confirm_token": token}).status_code == 200
    preview = _one(_turn(client, sid, "Undo that"), "preview")
    assert preview["mode"] == "rollback"
    _set_promo(11, owner="interloper")  # table moves → rollback would clobber it
    r = client.post(f"/v1/sessions/{sid}/restore", json={"confirm_token": preview["confirm_token"]})
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "STALE_PREVIEW"
    assert _promo(17)["status"] == "approved"
    assert _promo(11)["owner"] == "interloper"


# --- reads: LIMIT cap, validation, audit -----------------------------------------------


@pytest.mark.parametrize(
    ("sql", "limit"),
    [
        ("SELECT category FROM mart.dim_item LIMIT 100000", "LIMIT 500"),
        ("SELECT category FROM mart.dim_item LIMIT NULL", "LIMIT 500"),
        ("SELECT category FROM mart.dim_item LIMIT ALL", "LIMIT 500"),
        ("SELECT category FROM mart.dim_item LIMIT 10 % ", "LIMIT 500"),
        ("SELECT category FROM mart.dim_item LIMIT 7", "LIMIT 7"),
        ("SELECT category FROM mart.dim_item LIMIT 7 OFFSET 3", "LIMIT 7 OFFSET 3"),
    ],
)
def test_top_level_limit_is_capped(sql: str, limit: str) -> None:
    assert check_read_or_explain(sql).sql.endswith(limit)


def test_model_sql_with_unknown_column_is_not_executed(client) -> None:
    sid = _session(client)
    bad = "SELECT i.category, i.margin_column FROM mart.dim_item i"
    proposed = dispatch("propose_sql", {"intent": "x", "sql": bad}, _ctx(sid))
    assert proposed["error"] == "SQL_VALIDATE_ERROR"
    executed = dispatch("execute_read", {"sql": bad}, _ctx(sid))
    assert executed["error"] == "SQL_VALIDATE_ERROR"
    with connect() as conn:
        n = conn.execute(
            "SELECT count(*) AS n FROM audit_log WHERE session_id = %s AND kind = 'read'", (sid,)
        ).fetchone()["n"]
    assert n == 0  # denied reads never executed, so they are not audited


def test_unsupported_intent_without_sql(client) -> None:
    sid = _session(client)
    assert dispatch("propose_sql", {"intent": "tell me a joke"}, _ctx(sid))["error"] == (
        "UNSUPPORTED_INTENT"
    )


# --- E1 conversation: clarify → template → follow-up ----------------------------------


def test_e1_clarify_template_followup_and_session_state(client) -> None:
    from eval.fingerprint import expected_for, fingerprint, matches, seeded_scale

    sid = _session(client, "analyst")
    clarify = _one(_turn(client, sid, E1_Q), "clarify")
    prompt = " ".join(q["prompt"] for q in clarify["questions"]).lower()
    assert "fiscal year" in prompt and "quarter" in prompt

    second = _turn(client, sid, "Fiscal Q3 2001, all banners")
    result = _one(second, "result")
    assert "fiscal_year = 2001 AND d.fiscal_quarter = 3" in result["sql"]
    expected = expected_for(seeded_scale())
    assert expected is not None
    assert matches(fingerprint(execute_read(result["sql"]).rows), expected["e1"])

    ws = client.get(f"/v1/sessions/{sid}/working-set").json()
    assert {"mart.fact_store_sales", "mart.dim_item", "mart.dim_date"} <= set(ws["tables"])
    clarified = [a for a in ws["assumptions"] if a.get("source") == "clarify"]
    assert clarified and clarified[0]["answer"] == "Fiscal Q3 2001, all banners"
    assert any("margin" in a.get("text", "") for a in ws["assumptions"])

    third = _one(_turn(client, sid, "Break it down by region instead"), "result")
    assert "fiscal_year = 2001 AND d.fiscal_quarter = 3" in third["sql"]
    assert "region" in third["sql"]
    assert "mart.dim_store" in client.get(f"/v1/sessions/{sid}/working-set").json()["tables"]

    with connect() as conn:
        reads = conn.execute(
            "SELECT principal, llm_provider, llm_model, rowcount, duration_ms, sql_text "
            "FROM audit_log WHERE session_id = %s AND kind = 'read' ORDER BY created_at",
            (sid,),
        ).fetchall()
        roles = [m["role"] for m in repo.list_messages(conn, uuid.UUID(sid))]
    assert len(reads) == 2
    assert reads[0]["principal"] == "analyst"
    assert reads[0]["llm_provider"] == "mock" and reads[0]["llm_model"]
    assert reads[0]["rowcount"] > 0
    assert reads[0]["duration_ms"] is not None
    # tool calls and results are persisted for replay, in order
    assert roles[:4] == ["user", "assistant", "tool", "assistant"]
    assert roles.count("tool") >= 7


def test_same_store_uses_model_sql_path(client) -> None:
    sid = _session(client, "analyst")
    events = _turn(client, sid, "Same-store sales for East stores by fiscal week, 2001 vs 2000")
    assert "error" not in _names(events)
    assert "same_stores" in _one(events, "result")["sql"]


def test_catalog_version_bound_and_invalidation(client, monkeypatch) -> None:
    sid = _session(client, "analyst")
    with connect() as conn:
        session = repo.get_session(conn, uuid.UUID(sid))
    assert session["catalog_version"] == current_version()
    assert session["catalog_version"] != "v1"

    _turn(client, sid, E1_Q)
    with connect() as conn:
        assert repo.get_session(conn, uuid.UUID(sid))["working_set"]["slots"]

    monkeypatch.setattr(loop, "current_version", lambda: "schema-changed")
    _turn(client, sid, "Fiscal Q3 2001")
    with connect() as conn:
        session = repo.get_session(conn, uuid.UUID(sid))
    assert session["catalog_version"] == "schema-changed"
    # slots were dropped on invalidation, so the period alone is not enough for a template
    assert "metric" not in (session["working_set"].get("slots") or {})


# --- invariants -----------------------------------------------------------------------


def test_only_mock_llm_reads_golden_sql() -> None:
    pattern = re.compile(r"eval/golden|[\"']golden[\"']")
    offenders = [
        str(path.relative_to(ROOT))
        for path in (ROOT / "services").rglob("*.py")
        if pattern.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == ["services/agent/llm/adapter.py"]


def test_tools_expose_restore_but_never_execute_write() -> None:
    names = {t["function"]["name"] for t in tool_schemas()}
    assert "restore_write" in names
    assert "execute_write" not in names


def test_reset_helper_is_idempotent() -> None:
    reset_promos()
    assert _promo(17)["status"] == "draft"
    assert _promo(17)["owner"] == "steward"
    assert _promo(11)["owner"] == "marketing"


def test_confirm_without_or_with_bad_token_is_400(client) -> None:
    sid = _session(client)
    missing = client.post(f"/v1/sessions/{sid}/confirm", json={})
    assert missing.status_code == 400
    assert missing.json()["detail"]["code"] == "TOKEN_REQUIRED"
    bogus = client.post(f"/v1/sessions/{sid}/confirm", json={"confirm_token": "nope"})
    assert bogus.status_code == 400
    assert bogus.json()["detail"]["code"] == "TOKEN_INVALID"


def test_chat_ui_wires_restore_and_working_set(client) -> None:
    html = client.get("/").text
    assert 'kind === "restore" ? "restore" : "confirm"' in html
    assert "pendingToken = null;\n      document.getElementById(\"confirm-box\")" in html
    assert "{detail: r.statusText}" in html
    assert "undo that" in html
    assert html.count("refreshWorkingSet()") >= 3


# --- review fixes -----------------------------------------------------------------------


@pytest.mark.parametrize("questions", [["What year?"], "What year?"])
def test_ask_user_string_questions_then_next_turn(client, monkeypatch, questions) -> None:
    from services.agent.llm.adapter import LlmResponse, ToolCall, _turn_tail

    class Scripted:
        def complete(self, messages, tools=None):
            user, tail = _turn_tail(messages)
            if user == "first" and not tail:
                return LlmResponse(
                    content=None,
                    tool_calls=[
                        ToolCall(uuid.uuid4().hex, "ask_user", {"questions": questions})
                    ],
                )
            return LlmResponse(content="ok")

    monkeypatch.setattr(loop, "get_adapter", lambda: Scripted())
    sid = _session(client, "analyst")
    clarify = _one(_turn(client, sid, "first"), "clarify")
    assert clarify["questions"] == [{"prompt": "What year?"}]
    second = _turn(client, sid, "2001")
    assert "error" not in _names(second)
    assert _one(second, "text")["delta"] == "ok"
    ws = client.get(f"/v1/sessions/{sid}/working-set").json()
    assert {"source": "clarify", "question": "What year?", "answer": "2001"} in ws["assumptions"]


def test_create_session_survives_catalog_outage(client, monkeypatch) -> None:
    import services.control_api.main as api

    def boom():
        raise RuntimeError("minio down")

    monkeypatch.setattr(api, "current_version", boom)
    r = client.post("/v1/sessions", json={"tenant_id": "demo", "user_id": "analyst"})
    assert r.status_code == 200
    with connect() as conn:
        assert repo.get_session(conn, uuid.UUID(r.json()["session_id"]))["catalog_version"] is None


@pytest.mark.parametrize(
    ("intent", "pid"),
    [("Assign Winter Clearance to Merch", 17), ("Set owner of promo 11 to Merch", 11)],
)
def test_set_owner_from_intent_keeps_case(client, intent: str, pid: int) -> None:
    sid = _session(client)
    result = dispatch("propose_write", {"intent": intent}, _ctx(sid))
    assert result.get("confirm_token"), result
    assert result["promo_id"] == pid
    assert "owner = 'Merch'" in result["sql"]


def test_write_clarify_reply_resumes_propose_write(client, seed_promos) -> None:
    sid = _session(client)
    first = _turn(client, sid, "Approve the winter promo")
    assert "preview" not in _names(first)
    _one(first, "clarify")
    preview = _one(_turn(client, sid, "17"), "preview")
    assert preview["kind"] == "write"
    assert preview["preview_rows"][0][0] == 17
    assert "promo_id = 17" in preview["sql"]


def test_replay_drops_unanswered_calls_and_orphan_results() -> None:
    history = [
        {"role": "user", "body": {"text": "hi"}},
        {
            "role": "assistant",
            "body": {
                "text": "thinking",
                "tool_calls": [{"id": "lost", "name": "search_semantics", "arguments": {}}],
            },
        },
        {"role": "tool", "body": {"tool_call_id": "orphan", "name": "x", "content": "{}"}},
    ]
    assert loop._replay(history) == [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "thinking"},
    ]


def test_tool_exception_becomes_tool_error(client, monkeypatch) -> None:
    from services.agent.tools import registry

    def boom(args, ctx):
        raise RuntimeError("index offline")

    monkeypatch.setitem(registry.REGISTRY, "search_semantics", boom)
    sid = _session(client, "analyst")
    events = _turn(client, sid, E1_Q)
    assert _names(events)[-1] == "done"
    assert "error" not in _names(events)
    with connect() as conn:
        tools = [m for m in repo.list_messages(conn, uuid.UUID(sid)) if m["role"] == "tool"]
    assert any("TOOL_ERROR" in m["body"]["content"] for m in tools)


def test_restore_write_rejects_other_sessions_audit(client, seed_promos) -> None:
    sid_a, sid_b = _session(client), _session(client, "intruder")
    token = _approve(client, sid_a)["confirm_token"]
    committed = client.post(f"/v1/sessions/{sid_a}/confirm", json={"confirm_token": token})
    assert committed.status_code == 200, committed.text
    result = dispatch(
        "restore_write", {"audit_id": committed.json()["audit_id"]}, _ctx(sid_b, "intruder")
    )
    assert result["error"] == "NOTHING_TO_RESTORE"
    assert "confirm_token" not in result


def test_restore_write_placeholder_audit_id_undoes_latest(client, seed_promos) -> None:
    sid = _session(client)
    token = _approve(client, sid)["confirm_token"]
    committed = client.post(f"/v1/sessions/{sid}/confirm", json={"confirm_token": token})
    assert committed.status_code == 200, committed.text
    result = dispatch("restore_write", {"audit_id": "None"}, _ctx(sid))
    assert result["kind"] == "restore"
    assert result["audit_id"] == committed.json()["audit_id"]
    assert result["confirm_token"]


def test_sales_template_calendar_quarter(client) -> None:
    sid = _session(client, "analyst")
    result = dispatch("propose_sql", {"intent": "sales by region calendar Q2 2001"}, _ctx(sid))
    sql = result["sql"]
    assert "EXTRACT(YEAR FROM d.cal_date) = 2001" in sql
    assert "EXTRACT(QUARTER FROM d.cal_date) = 2" in sql
    assert "SUM(s.net_paid) AS sales" in sql
    assert "DESC" in sql
    assert execute_read(sql).rows


def _template(sid: str, intent: str, user_text: str) -> dict:
    return dispatch("propose_sql", {"intent": intent}, {**_ctx(sid, "analyst"), "user_text": user_text})


def test_template_reads_period_from_user_message(client) -> None:
    sid = _session(client, "analyst")
    result = _template(sid, "margin by class", "Gross margin percent by item class for fiscal Q1 2002.")
    assert "d.fiscal_year = 2002 AND d.fiscal_quarter = 1" in result["sql"]
    assert "i.class" in result["sql"]


@pytest.mark.parametrize(
    "question",
    [
        "Top 5 stores by sales in fiscal year 2001.",
        "Sales by store region for fiscal year 2000.",
        "Sales by brand for Electronics in fiscal Q4 2001.",
        "Units sold by brand for the Books category in fiscal year 2001.",
        "% change in sales by store region, fiscal 2001 vs fiscal 2000.",
        "Monthly sales for calendar year 2001.",
        "Sales by channel for fiscal year 2001.",
    ],
)
def test_template_hands_beyond_template_asks_back_to_the_model(client, question) -> None:
    sid = _session(client, "analyst")
    result = _template(sid, "sales by store", question)
    assert result["error"] == "UNSUPPORTED_INTENT"
    assert "pass it as `sql`" in result["message"]
    assert "clarify" not in result


def test_template_still_clarifies_when_the_user_gave_no_period(client) -> None:
    sid = _session(client, "analyst")
    assert "clarify" in _template(sid, "sales by category", "How did sales do by category last quarter?")
    nudged = _template(sid, "top stores by return rate", "Top stores by return rate.")
    assert "call ask_user" in nudged["message"]
    every_year = _template(sid, "sales by year", "Total sales for each fiscal year in the data.")
    assert "call ask_user" not in every_year["message"]


def test_store_region_is_a_grouping_not_a_region_named_store(client) -> None:
    sid = _session(client, "analyst")
    result = _template(sid, "margin by store region", "Gross margin percent by store region for fiscal Q3 2001.")
    assert "GROUP BY st.region" in result["sql"]
    assert "st.region = 'Store'" not in result["sql"]
