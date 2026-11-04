"""Control-store repositories — sessions, messages, tokens, glossary, allow-list."""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from services.control_store import tokens as token_mod
from services.control_store.tokens import (
    IssuedToken,
    TokenBindingError,
    TokenConflictError,
    TokenNotFoundError,
    hash_token,
)


def create_session(
    conn: psycopg.Connection,
    *,
    tenant_id: str,
    user_id: str,
    catalog_version: str | None = None,
    session_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    sid = session_id or uuid.uuid4()
    row = conn.execute(
        """
        INSERT INTO sessions (session_id, tenant_id, user_id, catalog_version)
        VALUES (%s, %s, %s, %s)
        RETURNING session_id, tenant_id, user_id, catalog_version, working_set, created_at
        """,
        (sid, tenant_id, user_id, catalog_version),
    ).fetchone()
    conn.commit()
    return dict(row)


def get_session(conn: psycopg.Connection, session_id: uuid.UUID) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT session_id, tenant_id, user_id, catalog_version, working_set, created_at "
        "FROM sessions WHERE session_id = %s",
        (session_id,),
    ).fetchone()
    return dict(row) if row else None


def update_working_set(
    conn: psycopg.Connection,
    session_id: uuid.UUID,
    working_set: dict[str, Any],
) -> None:
    conn.execute(
        "UPDATE sessions SET working_set = %s WHERE session_id = %s",
        (Jsonb(working_set), session_id),
    )
    conn.commit()


def set_catalog_version(
    conn: psycopg.Connection,
    session_id: uuid.UUID,
    catalog_version: str,
    working_set: dict[str, Any],
) -> None:
    conn.execute(
        "UPDATE sessions SET catalog_version = %s, working_set = %s WHERE session_id = %s",
        (catalog_version, Jsonb(working_set), session_id),
    )
    conn.commit()


def add_message(
    conn: psycopg.Connection,
    *,
    session_id: uuid.UUID,
    tenant_id: str,
    role: str,
    body: dict[str, Any],
) -> dict[str, Any]:
    row = conn.execute(
        """
        INSERT INTO messages (session_id, tenant_id, role, body)
        VALUES (%s, %s, %s, %s)
        RETURNING message_id, session_id, tenant_id, role, body, created_at
        """,
        (session_id, tenant_id, role, Jsonb(body)),
    ).fetchone()
    conn.commit()
    return dict(row)


def list_messages(
    conn: psycopg.Connection, session_id: uuid.UUID
) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT message_id, session_id, tenant_id, role, body, created_at "
        "FROM messages WHERE session_id = %s ORDER BY seq ASC",
        (session_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def store_confirm_token(
    conn: psycopg.Connection,
    *,
    tenant_id: str,
    session_id: uuid.UUID,
    sql_text: str,
    preview_hash: str | None = None,
    preview_canonical: str | None = None,
    purpose: str = "write",
    audit_id: uuid.UUID | str | None = None,
    ttl_sec: int | None = None,
) -> IssuedToken:
    if purpose not in token_mod.PURPOSES:
        raise ValueError(f"invalid token purpose: {purpose}")
    issued = token_mod.issue(preview_canonical, preview_hash=preview_hash, ttl_sec=ttl_sec)
    conn.execute(
        """
        INSERT INTO confirm_tokens
          (token_hash, tenant_id, session_id, preview_hash, sql_text, expires_at,
           purpose, audit_id)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            issued.token_hash,
            tenant_id,
            session_id,
            issued.preview_hash,
            sql_text,
            issued.expires_at,
            purpose,
            audit_id,
        ),
    )
    conn.commit()
    return issued


def consume_confirm_token(
    conn: psycopg.Connection,
    raw_token: str,
    *,
    session_id: uuid.UUID,
    tenant_id: str,
    purpose: str,
    audit_id: uuid.UUID | str | None = None,
) -> dict[str, Any]:
    """Atomically consume a token only when session, tenant, purpose (and audit) all match.

    Raises TokenBindingError (left unconsumed) on a mismatch, TokenConflictError on reuse,
    TokenNotFoundError when unknown or expired.
    """
    th = hash_token(raw_token)
    row = conn.execute(
        """
        UPDATE confirm_tokens
           SET consumed_at = now()
         WHERE token_hash = %s
           AND session_id = %s
           AND tenant_id = %s
           AND purpose = %s
           AND (%s::uuid IS NULL OR audit_id = %s::uuid)
           AND consumed_at IS NULL
           AND expires_at > now()
     RETURNING token_hash, tenant_id, session_id, preview_hash, sql_text,
               expires_at, consumed_at, purpose, audit_id
        """,
        (th, session_id, tenant_id, purpose, audit_id, audit_id),
    ).fetchone()
    if row:
        conn.commit()
        return dict(row)

    existing = conn.execute(
        "SELECT session_id, tenant_id, purpose, audit_id, consumed_at, expires_at "
        "FROM confirm_tokens WHERE token_hash = %s",
        (th,),
    ).fetchone()
    conn.rollback()
    if existing is None:
        raise TokenNotFoundError("unknown confirm token")
    if (
        str(existing["session_id"]) != str(session_id)
        or existing["tenant_id"] != tenant_id
        or existing["purpose"] != purpose
        or (audit_id is not None and str(existing["audit_id"]) != str(audit_id))
    ):
        raise TokenBindingError("confirm token is not bound to this session / purpose")
    if existing["consumed_at"] is not None:
        raise TokenConflictError("confirm token already consumed")
    raise TokenNotFoundError("confirm token expired")


def upsert_glossary_term(
    conn: psycopg.Connection,
    *,
    tenant_id: str,
    term_id: str,
    term: str,
    definition: str,
    sql_fragment: str | None = None,
    tables: list[str] | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO glossary_terms
          (term_id, tenant_id, term, definition, sql_fragment, tables, updated_at)
        VALUES (%s, %s, %s, %s, %s, %s, now())
        ON CONFLICT (tenant_id, term_id) DO UPDATE SET
          term = EXCLUDED.term,
          definition = EXCLUDED.definition,
          sql_fragment = EXCLUDED.sql_fragment,
          tables = EXCLUDED.tables,
          updated_at = now()
        """,
        (term_id, tenant_id, term, definition, sql_fragment, tables or []),
    )
    conn.commit()


def list_glossary(
    conn: psycopg.Connection, tenant_id: str
) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT term_id, tenant_id, term, definition, sql_fragment, tables, updated_at "
        "FROM glossary_terms WHERE tenant_id = %s ORDER BY term_id",
        (tenant_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def upsert_allow_list(
    conn: psycopg.Connection,
    *,
    tenant_id: str,
    table_name: str,
    column_name: str,
    allowed_values: dict[str, Any] | None,
) -> None:
    conn.execute(
        """
        INSERT INTO write_allow_list (tenant_id, table_name, column_name, allowed_values)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (tenant_id, table_name, column_name) DO UPDATE SET
          allowed_values = EXCLUDED.allowed_values
        """,
        (tenant_id, table_name, column_name, Jsonb(allowed_values) if allowed_values else None),
    )
    conn.commit()


def list_allow_list(
    conn: psycopg.Connection, tenant_id: str
) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT tenant_id, table_name, column_name, allowed_values "
        "FROM write_allow_list WHERE tenant_id = %s "
        "ORDER BY table_name, column_name",
        (tenant_id,),
    ).fetchall()
    return [dict(r) for r in rows]
