"""Audit log writers for read / write / restore."""

from __future__ import annotations

import uuid
from typing import Any

import psycopg
from psycopg.types.json import Jsonb


def write_audit(
    conn: psycopg.Connection,
    *,
    tenant_id: str,
    principal: str,
    kind: str,
    sql_text: str,
    session_id: uuid.UUID | None = None,
    rowcount: int | None = None,
    duration_ms: int | None = None,
    before_snapshot_id: str | None = None,
    after_snapshot_id: str | None = None,
    table_name: str | None = None,
    row_keys: dict[str, Any] | list[Any] | None = None,
    llm_provider: str | None = None,
    llm_model: str | None = None,
) -> dict[str, Any]:
    if kind not in {"read", "write", "restore"}:
        raise ValueError(f"invalid audit kind: {kind}")
    row = conn.execute(
        """
        INSERT INTO audit_log (
          tenant_id, session_id, principal, kind, sql_text, rowcount, duration_ms,
          before_snapshot_id, after_snapshot_id, table_name, row_keys,
          llm_provider, llm_model
        ) VALUES (
          %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
        )
        RETURNING audit_id, tenant_id, session_id, principal, kind, created_at
        """,
        (
            tenant_id,
            session_id,
            principal,
            kind,
            sql_text,
            rowcount,
            duration_ms,
            before_snapshot_id,
            after_snapshot_id,
            table_name,
            Jsonb(row_keys) if row_keys is not None else None,
            llm_provider,
            llm_model,
        ),
    ).fetchone()
    conn.commit()
    return dict(row)


def latest_write_for_session(
    conn: psycopg.Connection, session_id: uuid.UUID
) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT * FROM audit_log
         WHERE session_id = %s AND kind = 'write'
         ORDER BY created_at DESC
         LIMIT 1
        """,
        (session_id,),
    ).fetchone()
    return dict(row) if row else None


def get_audit(conn: psycopg.Connection, audit_id: uuid.UUID | str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM audit_log WHERE audit_id = %s", (audit_id,)).fetchone()
    return dict(row) if row else None


def restore_of(conn: psycopg.Connection, audit_id: uuid.UUID | str) -> dict[str, Any] | None:
    """The restore audit row that undid write `audit_id`, if any."""
    row = conn.execute(
        """
        SELECT * FROM audit_log
         WHERE kind = 'restore' AND row_keys->>'restores_audit_id' = %s
         ORDER BY created_at DESC
         LIMIT 1
        """,
        (str(audit_id),),
    ).fetchone()
    return dict(row) if row else None
