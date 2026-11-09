"""Control API — FastAPI HTTP + SSE."""

from __future__ import annotations

import json
import logging
import os
import uuid
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from services.agent.llm.adapter import is_mock_mode, llm_identity, model, ollama_up, provider
from services.agent.loop import run_turn
from services.catalog.iceberg_catalog import current_version
from services.control_store import audit, repo
from services.control_store.db import connect, dsn
from services.control_store.repo import list_allow_list
from services.control_store.tokens import (
    TokenBindingError,
    TokenConflictError,
    TokenNotFoundError,
)
from services.execution.duckdb_exec import WriteConflict, WriteResult, apply_write_plan
from services.execution.restore import apply_restore, plan_restore
from services.observability import metrics
from services.policy.sql_policy import PolicyDenied, validate_sql_fragment
from services.policy.write_policy import check_write

ROOT = Path(__file__).resolve().parents[2]
log = logging.getLogger(__name__)
TEMPLATES = Jinja2Templates(directory=str(ROOT / "apps" / "chat" / "templates"))

app = FastAPI(title="otf-agentic-sql", version="0.1.0")
static_dir = ROOT / "apps" / "chat" / "static"
if static_dir.is_dir():
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


class SessionIn(BaseModel):
    tenant_id: str = "demo"
    user_id: str = "analyst"


class TurnIn(BaseModel):
    text: str


class ConfirmIn(BaseModel):
    confirm_token: str | None = None


class GlossaryIn(BaseModel):
    term: str
    definition: str
    sql_fragment: str | None = None
    tables: list[str] = Field(default_factory=list)


class RestoreIn(BaseModel):
    audit_id: uuid.UUID | None = None
    confirm_token: str | None = None


def _fail(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message})


def _consume(
    conn: Any,
    session: dict[str, Any],
    raw: str,
    *,
    purpose: str,
    audit_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    try:
        return repo.consume_confirm_token(
            conn,
            raw,
            session_id=session["session_id"],
            tenant_id=session["tenant_id"],
            purpose=purpose,
            audit_id=audit_id,
        )
    except TokenBindingError as exc:
        _write_metric(purpose, "token_invalid", "TOKEN_BINDING", session)
        raise _fail(403, "TOKEN_BINDING", str(exc)) from exc
    except TokenConflictError as exc:
        _write_metric(purpose, "token_invalid", "TOKEN_REUSED", session)
        raise _fail(409, "TOKEN_REUSED", str(exc)) from exc
    except TokenNotFoundError as exc:
        _write_metric(purpose, "token_invalid", "TOKEN_INVALID", session)
        raise _fail(400, "TOKEN_INVALID", str(exc)) from exc


def _write_metric(purpose: str, result: str, code: str, session: dict[str, Any]) -> None:
    metrics.inc("otf_write_total", kind=purpose, result=result)
    metrics.log_event(
        purpose,
        session_id=session.get("session_id"),
        tenant_id=session.get("tenant_id"),
        code=code,
    )


def _committed(
    session: dict[str, Any], kind: str, wr: WriteResult
) -> dict[str, Any]:
    """Audit only after the Iceberg commit succeeded (LLD invariant)."""
    llm_provider, llm_model = llm_identity()
    keys = json.loads(json.dumps(wr.row_keys, default=str))
    with connect() as conn:
        row = audit.write_audit(
            conn,
            tenant_id=session["tenant_id"],
            session_id=session["session_id"],
            principal=session["user_id"],
            kind=kind,
            sql_text=wr.sql,
            rowcount=wr.rowcount,
            duration_ms=wr.duration_ms,
            before_snapshot_id=wr.before_snapshot_id,
            after_snapshot_id=wr.after_snapshot_id,
            table_name=wr.table_name,
            row_keys=keys,
            llm_provider=llm_provider,
            llm_model=llm_model,
        )
    return {
        "status": "committed" if kind == "write" else "restored",
        "rowcount": wr.rowcount,
        "before_snapshot_id": wr.before_snapshot_id,
        "after_snapshot_id": wr.after_snapshot_id,
        "audit_id": str(row["audit_id"]),
        "row_keys": keys,
    }


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


@app.get("/", response_class=HTMLResponse)
def chat_home(request: Request) -> HTMLResponse:
    return TEMPLATES.TemplateResponse(
        request,
        "index.html",
        {"api_base": "/v1"},
    )


@app.get("/v1/health")
def health() -> dict[str, Any]:
    pg_ok = False
    try:
        with connect() as conn:
            conn.execute("SELECT 1")
        pg_ok = True
    except Exception:  # noqa: BLE001
        pg_ok = False
    minio_ok = False
    try:
        endpoint = os.environ.get("MINIO_ENDPOINT", "http://127.0.0.1:9000")
        r = httpx.get(endpoint.rstrip("/") + "/minio/health/live", timeout=2.0)
        minio_ok = r.status_code == 200
    except Exception:  # noqa: BLE001
        minio_ok = False
    mock = is_mock_mode()
    ol = True if mock else ollama_up()
    if not mock:
        metrics.set_gauge("otf_ollama_up", 1.0 if ol else 0.0)
    ok = pg_ok and ol
    return {
        "ok": ok,
        "ollama": ol,
        "postgres": pg_ok,
        "minio": minio_ok,
        "llm_provider": "mock" if mock else provider(),
        "llm_model": model(),
        "dsn_host": dsn().split("@")[-1] if "@" in dsn() else "local",
    }


@app.get("/v1/metrics", response_class=PlainTextResponse)
def metrics_text() -> str:
    if not is_mock_mode():
        metrics.set_gauge("otf_ollama_up", 1.0 if ollama_up(timeout=1.0) else 0.0)
    return metrics.render()


@app.post("/v1/sessions")
def create_session(body: SessionIn) -> dict[str, Any]:
    try:
        version = current_version()
    except Exception:  # noqa: BLE001 — catalog unreachable: run_turn sets the version later
        log.exception("catalog version unavailable at session create")
        version = None
    with connect() as conn:
        row = repo.create_session(
            conn,
            tenant_id=body.tenant_id,
            user_id=body.user_id,
            catalog_version=version,
        )
    return {"session_id": str(row["session_id"]), "api_version": "1"}


@app.get("/v1/sessions/{session_id}/working-set")
def working_set(session_id: uuid.UUID) -> dict[str, Any]:
    with connect() as conn:
        s = repo.get_session(conn, session_id)
    if not s:
        raise HTTPException(404, "session not found")
    ws = s.get("working_set") or {"tables": [], "assumptions": []}
    return ws


@app.post("/v1/sessions/{session_id}/turns")
def post_turn(session_id: uuid.UUID, body: TurnIn) -> StreamingResponse:
    with connect() as conn:
        s = repo.get_session(conn, session_id)
    if not s:
        raise HTTPException(404, "session not found")
    tenant_id = s["tenant_id"]

    def gen():
        for ev in run_turn(
            session_id=session_id, tenant_id=tenant_id, user_text=body.text
        ):
            yield _sse(ev["event"], ev["data"])

    return StreamingResponse(gen(), media_type="text/event-stream")


@app.post("/v1/sessions/{session_id}/confirm")
def confirm_write(session_id: uuid.UUID, body: ConfirmIn) -> dict[str, Any]:
    if not body.confirm_token:
        raise _fail(400, "TOKEN_REQUIRED", "confirm needs the confirm_token from a write preview")
    with connect() as conn:
        s = repo.get_session(conn, session_id)
        if not s:
            raise HTTPException(404, "session not found")
        tok = _consume(conn, s, body.confirm_token, purpose="write")
        allow = list_allow_list(conn, s["tenant_id"])

    try:
        plan = check_write(tok["sql_text"], allow_list=allow, tenant_id=s["tenant_id"])
        wr = apply_write_plan(plan, expected_preview_hash=tok["preview_hash"])
    except WriteConflict as exc:
        _write_metric("write", "conflict", exc.code, s)
        raise _fail(409, exc.code, str(exc)) from exc
    except PolicyDenied as exc:
        _write_metric("write", "denied", exc.code, s)
        raise _fail(403, exc.code, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 — no stack to the client, no success audit
        log.exception("confirm write failed for session %s", session_id)
        _write_metric("write", "failed", "WRITE_FAIL", s)
        raise _fail(500, "WRITE_FAIL", type(exc).__name__) from exc
    _write_metric("write", "committed", "OK", s)
    return _committed(s, "write", wr)


@app.post("/v1/sessions/{session_id}/restore")
def restore(session_id: uuid.UUID, body: RestoreIn) -> dict[str, Any]:
    if not body.confirm_token:
        raise _fail(400, "TOKEN_REQUIRED", "restore needs a confirm_token from a restore preview")
    with connect() as conn:
        s = repo.get_session(conn, session_id)
        if not s:
            raise HTTPException(404, "session not found")
        tok = _consume(conn, s, body.confirm_token, purpose="restore", audit_id=body.audit_id)
        target = audit.get_audit(conn, tok["audit_id"]) if tok.get("audit_id") else None
        if not target or str(target.get("session_id")) != str(session_id):
            raise _fail(400, "TOKEN_INVALID", "restore token has no write audit in this session")
        if audit.restore_of(conn, target["audit_id"]):
            raise _fail(409, "NOTHING_TO_RESTORE", "that write was already restored")

    try:
        plan = plan_restore(target)
        if plan.preview_hash != tok["preview_hash"]:
            raise WriteConflict("STALE_PREVIEW", "table changed since the restore preview")
        wr = apply_restore(plan)
    except WriteConflict as exc:
        _write_metric("restore", "conflict", exc.code, s)
        raise _fail(409, exc.code, str(exc)) from exc
    except PolicyDenied as exc:
        _write_metric("restore", "denied", exc.code, s)
        raise _fail(403, exc.code, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        log.exception("restore failed for session %s", session_id)
        _write_metric("restore", "failed", "WRITE_FAIL", s)
        raise _fail(500, "WRITE_FAIL", type(exc).__name__) from exc
    _write_metric("restore", "committed", "OK", s)
    return {**_committed(s, "restore", wr), "mode": plan.mode}


@app.get("/v1/glossary/terms")
def glossary_list(tenant_id: str = "demo") -> dict[str, Any]:
    with connect() as conn:
        terms = repo.list_glossary(conn, tenant_id)
    return {"terms": terms}


@app.put("/v1/glossary/terms/{term_id}")
def glossary_put(
    term_id: str,
    body: GlossaryIn,
    x_role: str | None = Header(default=None, alias="X-Role"),
    tenant_id: str = "demo",
) -> dict[str, Any]:
    if x_role != "owner":
        raise HTTPException(403, "owner role required")
    fragment = None
    if body.sql_fragment:
        try:
            fragment = validate_sql_fragment(body.sql_fragment)
        except PolicyDenied as exc:
            raise _fail(400, exc.code, str(exc)) from exc
    with connect() as conn:
        repo.upsert_glossary_term(
            conn,
            tenant_id=tenant_id,
            term_id=term_id,
            term=body.term,
            definition=body.definition,
            sql_fragment=fragment,
            tables=body.tables,
        )
    return {"term_id": term_id}


def main() -> None:
    import uvicorn

    workers = int(os.environ.get("UVICORN_WORKERS", "1"))
    uvicorn.run(
        "services.control_api.main:app",
        host=os.environ.get("API_HOST", "127.0.0.1"),
        port=int(os.environ.get("API_PORT", "8088")),
        workers=workers,
    )


if __name__ == "__main__":
    main()
