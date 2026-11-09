"""Hand-rolled agent tool loop."""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import uuid
from typing import Any, Iterator

import sqlglot
from sqlglot import exp

from services.agent.llm.adapter import get_adapter
from services.agent.tools.registry import dispatch, tool_schemas
from services.catalog.iceberg_catalog import current_version, schema_map
from services.control_store import repo
from services.control_store.db import connect
from services.observability import metrics
from services.semantic.sanitize import sanitize

_TOOL_STAGE = {"search_semantics": "semantics", "execute_read": "execute", "explain_sql": "execute"}

SYSTEM = (
    "You are a retail analytics assistant on an Iceberg mart (tables mart.fact_store_sales, "
    "mart.fact_store_returns, mart.fact_inventory, mart.dim_date, mart.dim_store, mart.dim_item, "
    "mart.dim_customer, mart.dim_promotion, mart.dim_warehouse). "
    "The owner glossary below defines business terms (sales, margin, same-store, return rate, "
    "promo lift, weeks of supply, new customer, …) — apply those definitions exactly and never "
    "invent your own; search_semantics finds more catalog detail. "
    "Never invent columns or values: filter on the sample values listed with each column, and use "
    "describe_table when unsure. "
    "If a period, as-of date or promotion is missing, call ask_user once, then continue. "
    "For SELECTs call propose_sql, then execute_read with the SQL it returns. Omit `sql` only "
    "for margin or sales by category|class|brand|region|store in one fiscal/calendar quarter; "
    "for anything else (period comparisons, promotions, returns, inventory, customers, stores) "
    "write the SELECT yourself with schema-qualified mart.<table> names and compute what was "
    "asked (e.g. % change, rate, lift) in SQL. Inventory on_hand_qty is semi-additive: never "
    "SUM it; use AVG at one inv_date. "
    "For writes (approve, activate, end a promotion) call propose_write right away with the "
    "user's words as intent — it resolves the promotion by name and asks if ambiguous; never "
    "claim you executed a write; the user confirms in the UI. To undo a write use "
    "restore_write. Keep answers short and cite the SQL you ran."
)


_VALUE_CAP = 12
_NOT_SAMPLED = re.compile(r"name|email|phone|address|birth|ssn", re.IGNORECASE)
_VALUES: dict[str, dict[str, list[str]]] = {}
_VALUES_LOCK = threading.Lock()


def _glossary_inline_max() -> int:
    return int(os.environ.get("GLOSSARY_INLINE_MAX", "30"))


def _sample_values(version: str) -> dict[str, list[str]]:
    """Distinct values of low-cardinality string columns (≤ _VALUE_CAP), cached per catalog version."""
    with _VALUES_LOCK:
        if version in _VALUES:
            return _VALUES[version]
    from services.execution.duckdb_exec import execute_read

    found: dict[str, list[str]] = {}
    for table, cols in schema_map("mart").items():
        for col, typ in cols.items():
            if "str" not in typ.lower() or _NOT_SAMPLED.search(col):
                continue
            rows = execute_read(
                f"SELECT DISTINCT {col} FROM mart.{table} WHERE {col} IS NOT NULL "
                f"ORDER BY 1 LIMIT {_VALUE_CAP + 1}"
            ).rows
            if len(rows) <= _VALUE_CAP:
                found[f"{table}.{col}"] = [sanitize(str(r[0]))[:40] for r in rows]
    with _VALUES_LOCK:
        _VALUES[version] = found
    return found


def _glossary_lines(tenant_id: str, query: str) -> list[str]:
    """Whole owner glossary while it is small; otherwise the terms retrieved for this question."""
    with connect() as conn:
        terms = repo.list_glossary(conn, tenant_id)
    if len(terms) > _glossary_inline_max():
        from services.semantic.index import search_semantics

        refs = {
            h["ref"] for h in search_semantics(query, tenant_id=tenant_id, k=8) if h["kind"] == "glossary"
        }
        terms = [t for t in terms if t["term_id"] in refs]
    return [sanitize(f"- {t['term']} ({t['term_id']}): {t['definition']}") for t in terms]


def _system_prompt(tenant_id: str = "demo", query: str = "", version: str | None = None) -> str:
    values = _sample_values(version) if version else {}

    def column(table: str, col: str) -> str:
        sample = values.get(f"{table}.{col}")
        return f"{col} [{'|'.join(sample)}]" if sample else col

    tables = "; ".join(
        f"mart.{name}({', '.join(column(name, c) for c in cols)})"
        for name, cols in sorted(schema_map("mart").items())
    )
    prompt = f"{SYSTEM}\nColumns (all values in brackets): {tables}."
    glossary = _glossary_lines(tenant_id, query)
    if glossary:
        prompt += "\nOwner glossary (authoritative):\n" + "\n".join(glossary)
    return prompt


def _max_rounds() -> int:
    return int(os.environ.get("MAX_TOOL_ROUNDS", "6"))


def _empty_working_set() -> dict[str, Any]:
    return {"tables": [], "assumptions": [], "slots": {}, "pending_clarify": None}


def redact(value: Any) -> Any:
    """Raw confirm tokens never reach `messages` or the model — replace with `[token]`."""
    if isinstance(value, dict):
        return {
            k: ("[token]" if k == "confirm_token" and v else redact(v)) for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def _tool_content(result: dict[str, Any]) -> str:
    return json.dumps(redact(result), default=str)[:8000]


def _replay(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Persisted user / assistant(tool_calls) / tool messages → chat messages, in `seq` order.

    Tool calls without a stored result (an interrupted turn) and orphan results are dropped
    so the replayed history stays well-formed for the OpenAI-compatible API.
    """
    raw: list[dict[str, Any]] = []
    for m in history:
        role = m["role"]
        body = m["body"] if isinstance(m["body"], dict) else {}
        if role == "user":
            raw.append({"role": "user", "content": body.get("text", "")})
        elif role == "assistant":
            msg: dict[str, Any] = {"role": "assistant", "content": body.get("text") or ""}
            calls = body.get("tool_calls") or []
            if calls:
                msg["tool_calls"] = [
                    {
                        "id": c["id"],
                        "type": "function",
                        "function": {
                            "name": c["name"],
                            "arguments": json.dumps(c.get("arguments") or {}),
                        },
                    }
                    for c in calls
                ]
            raw.append(msg)
        elif role == "tool":
            raw.append(
                {
                    "role": "tool",
                    "tool_call_id": body.get("tool_call_id"),
                    "content": body.get("content", ""),
                }
            )
    answered = {m["tool_call_id"] for m in raw if m["role"] == "tool"}
    called: set[str] = set()
    out: list[dict[str, Any]] = []
    for m in raw:
        if m["role"] == "assistant" and "tool_calls" in m:
            kept = [c for c in m["tool_calls"] if c["id"] in answered]
            called |= {c["id"] for c in kept}
            if kept:
                m = {**m, "tool_calls": kept}
            else:
                m = {"role": "assistant", "content": m["content"]}
                if not m["content"]:
                    continue
        elif m["role"] == "tool" and m["tool_call_id"] not in called:
            continue
        out.append(m)
    return out


def _mart_tables(sql: str) -> list[str]:
    try:
        tree = sqlglot.parse_one(sql, read="duckdb")
    except sqlglot.errors.ParseError:
        return []
    return sorted(
        {f"mart.{t.name.lower()}" for t in tree.find_all(exp.Table) if t.text("db").lower() == "mart"}
    )


def update_working_set(
    working_set: dict[str, Any], tool: str, args: dict[str, Any], result: dict[str, Any]
) -> dict[str, Any]:
    """Fold one tool result into the session working set (BB-20)."""
    ws = {**_empty_working_set(), **working_set}
    if not isinstance(result, dict) or result.get("error"):
        return ws
    tables = list(ws.get("tables") or [])
    if tool == "describe_table" and args.get("name"):
        name = str(args["name"]).lower()
        tables.append(name if name.startswith("mart.") else f"mart.{name}")
    elif tool == "execute_read" and "rows" in result:
        tables += _mart_tables(result.get("sql") or "")
    ws["tables"] = list(dict.fromkeys(tables))
    if tool == "propose_sql":
        if isinstance(result.get("slots"), dict):
            ws["slots"] = result["slots"]
        if result.get("assumptions"):
            kept = [a for a in ws.get("assumptions") or [] if a.get("source") != "propose_sql"]
            ws["assumptions"] = kept + [
                {"source": "propose_sql", "text": text} for text in result["assumptions"]
            ]
    return ws


def _answer_pending_clarify(ws: dict[str, Any], user_text: str) -> dict[str, Any]:
    pending = ws.get("pending_clarify")
    if not pending:
        return ws
    prompts = "; ".join(
        str(q.get("prompt") or q.get("id") or "") for q in pending.get("questions") or []
    )
    assumptions = list(ws.get("assumptions") or [])
    assumptions.append({"source": "clarify", "question": prompts, "answer": user_text})
    return {**ws, "assumptions": assumptions, "pending_clarify": None}


def _preview_event(name: str, result: dict[str, Any]) -> dict[str, Any]:
    return {
        "event": "preview",
        "data": {
            "kind": result.get("kind") or ("restore" if name == "restore_write" else "write"),
            "nl": result.get("nl"),
            "sql": result.get("sql"),
            "table": result.get("table"),
            "rowcount": result.get("rowcount"),
            "confirm_token": result.get("confirm_token"),
            "preview_rows": result.get("preview_rows"),
            "columns": result.get("columns"),
            "mode": result.get("mode"),
            "audit_id": result.get("audit_id"),
        },
    }


def _safe_dispatch(name: str, args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    try:
        result = dispatch(name, args, ctx)
    except Exception as exc:  # noqa: BLE001 — a failing tool is a tool error, not a dead turn
        logging.getLogger(__name__).exception("tool %s failed", name)
        result = {"error": "TOOL_ERROR", "message": f"{type(exc).__name__}: {exc}"}
    if not isinstance(result, dict):
        result = {"error": "TOOL_ERROR", "message": "tool returned a non-object"}
    return json.loads(json.dumps(result, default=str))


def run_turn(
    *,
    session_id: uuid.UUID,
    tenant_id: str,
    user_text: str,
) -> Iterator[dict[str, Any]]:
    """Yield SSE-shaped event dicts: {event, data}, recording stage timings and a turn log line."""
    started = time.perf_counter()
    last = "done"
    for event in _run_turn(session_id=session_id, tenant_id=tenant_id, user_text=user_text):
        if event["event"] in {"clarify", "result", "preview", "error"}:
            last = event["data"].get("code") if event["event"] == "error" else event["event"]
        yield event
    metrics.log_event(
        "turn",
        session_id=session_id,
        tenant_id=tenant_id,
        code=last,
        duration_ms=int((time.perf_counter() - started) * 1000),
    )


def _run_turn(
    *,
    session_id: uuid.UUID,
    tenant_id: str,
    user_text: str,
) -> Iterator[dict[str, Any]]:
    t_plan = time.perf_counter()
    yield {"event": "progress", "data": {"stage": "plan"}}

    with connect() as conn:
        session = repo.get_session(conn, session_id)
        if not session:
            yield {"event": "error", "data": {"code": "NOT_FOUND", "message": "session"}}
            yield {"event": "done", "data": {}}
            return

    working_set = {**_empty_working_set(), **(session.get("working_set") or {})}
    try:
        version = current_version()
    except Exception:  # noqa: BLE001 — catalog unreachable: keep the session state as-is
        version = None
    if version and version != session.get("catalog_version"):
        working_set = _empty_working_set()
        with connect() as conn:
            repo.set_catalog_version(conn, session_id, version, working_set)
        metrics.inc("otf_catalog_invalidations_total", tenant_id=tenant_id)
        yield {"event": "progress", "data": {"stage": "catalog_invalidated", "version": version}}
    working_set = _answer_pending_clarify(working_set, user_text)

    with connect() as conn:
        repo.add_message(
            conn,
            session_id=session_id,
            tenant_id=tenant_id,
            role="user",
            body={"text": user_text},
        )
        repo.update_working_set(conn, session_id, working_set)
        history = repo.list_messages(conn, session_id)

    ctx = {
        "tenant_id": tenant_id,
        "session_id": session_id,
        "principal": session.get("user_id"),
        "working_set": working_set,
        "user_text": user_text,
    }

    def save(message: tuple[str, dict[str, Any]] | None = None) -> None:
        with connect() as conn:
            if message:
                repo.add_message(
                    conn, session_id=session_id, tenant_id=tenant_id, role=message[0], body=message[1]
                )
            repo.update_working_set(conn, session_id, ctx["working_set"])

    system = _system_prompt(tenant_id, user_text, version)
    messages: list[dict[str, Any]] = [{"role": "system", "content": system}, *_replay(history)]
    if messages[-1].get("role") != "user":
        messages.append({"role": "user", "content": user_text})

    adapter = get_adapter()
    tools = tool_schemas()
    metrics.observe("otf_turn_stage_seconds", time.perf_counter() - t_plan, stage="plan", tenant_id=tenant_id)

    for round_i in range(_max_rounds()):
        yield {"event": "progress", "data": {"stage": "llm", "round": round_i}}
        t_llm = time.perf_counter()
        try:
            resp = adapter.complete(messages, tools=tools)
            metrics.observe(
                "otf_turn_stage_seconds",
                time.perf_counter() - t_llm,
                stage="llm" if resp.tool_calls else "narrate",
                tenant_id=tenant_id,
            )
        except Exception as exc:  # noqa: BLE001
            yield {
                "event": "error",
                "data": {"code": "LLM_UNAVAILABLE", "message": str(exc)},
            }
            yield {"event": "done", "data": {}}
            return

        if resp.tool_calls:
            calls = [
                {"id": tc.id, "name": tc.name, "arguments": redact(tc.arguments)}
                for tc in resp.tool_calls
            ]
            messages.append(
                {
                    "role": "assistant",
                    "content": resp.content,
                    "tool_calls": [
                        {
                            "id": c["id"],
                            "type": "function",
                            "function": {"name": c["name"], "arguments": json.dumps(c["arguments"])},
                        }
                        for c in calls
                    ],
                }
            )
            save(("assistant", {"text": resp.content, "tool_calls": calls}))
            for tc in resp.tool_calls:
                yield {"event": "progress", "data": {"stage": "tool", "name": tc.name}}
                t_tool = time.perf_counter()
                result = _safe_dispatch(tc.name, tc.arguments, ctx)
                metrics.observe(
                    "otf_turn_stage_seconds",
                    time.perf_counter() - t_tool,
                    stage=_TOOL_STAGE.get(tc.name, "tool"),
                    tenant_id=tenant_id,
                )
                if tc.name in {"propose_sql", "execute_read"}:
                    metrics.inc("otf_sql_outcome_total", outcome=metrics.sql_outcome(result))
                content = _tool_content(result)
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": content})
                ctx["working_set"] = update_working_set(
                    ctx["working_set"], tc.name, tc.arguments, result
                )
                if "clarify" in result:
                    ctx["working_set"]["pending_clarify"] = result["clarify"]
                    save(("tool", {"tool_call_id": tc.id, "name": tc.name, "content": content}))
                    yield {"event": "clarify", "data": result["clarify"]}
                    yield {"event": "done", "data": {}}
                    return
                save(("tool", {"tool_call_id": tc.id, "name": tc.name, "content": content}))
                if tc.name in {"propose_write", "restore_write"} and result.get("confirm_token"):
                    yield _preview_event(tc.name, result)
                if tc.name == "execute_read" and "rows" in result:
                    yield {
                        "event": "result",
                        "data": {
                            "columns": result.get("columns"),
                            "rows": result.get("rows"),
                            "sql": result.get("sql"),
                        },
                    }
            continue

        text = resp.content or ""
        if text:
            yield {"event": "text", "data": {"delta": text}}
            save(("assistant", {"text": text}))
        yield {"event": "done", "data": {}}
        return

    yield {"event": "error", "data": {"code": "MAX_ROUNDS", "message": "tool loop limit"}}
    yield {"event": "done", "data": {}}
