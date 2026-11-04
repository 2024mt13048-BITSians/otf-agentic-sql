"""Control plane repo tests — no LLM."""

from __future__ import annotations

import os

import pytest
from psycopg.types.json import Jsonb

from services.control_store import audit, repo
from services.control_store.db import connect, dsn
from services.control_store.migrate import apply_migrations
from services.control_store.seed_control import seed_control
from services.control_store.tokens import (
    TokenBindingError,
    TokenConflictError,
    TokenNotFoundError,
)

CONTROL_TABLES = [
    "sessions",
    "messages",
    "audit_log",
    "confirm_tokens",
    "glossary_terms",
    "write_allow_list",
    "semantic_chunks",
]


@pytest.fixture(scope="module")
def migrated():
    os.environ.setdefault(
        "POSTGRES_DSN",
        "postgresql://otf:otf_dev_change_me@127.0.0.1:5432/otf_control",
    )
    try:
        with connect() as conn:
            conn.execute("SELECT 1")
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"Postgres unavailable: {exc}")
    apply_migrations()
    seed_control(tenant_id="demo")
    return True


def test_dsn_configured(migrated) -> None:
    assert "postgresql" in dsn()


def test_every_control_table_has_tenant_id(migrated) -> None:
    with connect() as conn:
        for table in CONTROL_TABLES:
            row = conn.execute(
                """
                SELECT 1 FROM information_schema.columns
                 WHERE table_schema = 'public'
                   AND table_name = %s
                   AND column_name = 'tenant_id'
                """,
                (table,),
            ).fetchone()
            assert row, f"{table} missing tenant_id"


def test_session_round_trip(migrated) -> None:
    with connect() as conn:
        created = repo.create_session(conn, tenant_id="demo", user_id="analyst-1")
        sid = created["session_id"]
        got = repo.get_session(conn, sid)
        assert got is not None
        assert got["tenant_id"] == "demo"
        assert got["user_id"] == "analyst-1"
        repo.add_message(
            conn,
            session_id=sid,
            tenant_id="demo",
            role="user",
            body={"text": "margin this quarter?"},
        )
        msgs = repo.list_messages(conn, sid)
        assert len(msgs) == 1
        assert msgs[0]["role"] == "user"


def test_confirm_token_single_use(migrated) -> None:
    with connect() as conn:
        session = repo.create_session(conn, tenant_id="demo", user_id="steward")
        sid = session["session_id"]
        issued = repo.store_confirm_token(
            conn,
            tenant_id="demo",
            session_id=sid,
            sql_text="UPDATE mart.dim_promotion SET status='approved' WHERE promo_id=17 AND status='draft'",
            preview_canonical="promo_id=17|draft->approved",
            ttl_sec=600,
        )
        bind = {"session_id": sid, "tenant_id": "demo", "purpose": "write"}
        first = repo.consume_confirm_token(conn, issued.raw, **bind)
        assert first["sql_text"].startswith("UPDATE")
        with pytest.raises(TokenConflictError):
            repo.consume_confirm_token(conn, issued.raw, **bind)


def test_confirm_token_unknown(migrated) -> None:
    with connect() as conn:
        sid = repo.create_session(conn, tenant_id="demo", user_id="steward")["session_id"]
        with pytest.raises(TokenNotFoundError):
            repo.consume_confirm_token(
                conn, "not-a-real-token", session_id=sid, tenant_id="demo", purpose="write"
            )


@pytest.mark.parametrize(
    "override",
    [
        {"session": "other"},
        {"tenant_id": "other-tenant"},
        {"purpose": "restore"},
        {"audit_id": "00000000-0000-0000-0000-000000000001"},
    ],
)
def test_confirm_token_binding_mismatch_leaves_token_usable(migrated, override) -> None:
    with connect() as conn:
        sid = repo.create_session(conn, tenant_id="demo", user_id="steward")["session_id"]
        other = repo.create_session(conn, tenant_id="demo", user_id="intruder")["session_id"]
        issued = repo.store_confirm_token(
            conn,
            tenant_id="demo",
            session_id=sid,
            sql_text="UPDATE mart.dim_promotion SET owner = 'x' WHERE promo_id = 17",
            preview_hash="h" * 64,
        )
        bind = {"session_id": sid, "tenant_id": "demo", "purpose": "write"}
        bad = {**bind, **{k: v for k, v in override.items() if k != "session"}}
        if "session" in override:
            bad["session_id"] = other
        with pytest.raises(TokenBindingError):
            repo.consume_confirm_token(conn, issued.raw, **bad)
        tok = repo.consume_confirm_token(conn, issued.raw, **bind)
        assert tok["preview_hash"] == "h" * 64
        assert tok["purpose"] == "write"


def test_restore_token_carries_purpose_and_audit(migrated) -> None:
    with connect() as conn:
        sid = repo.create_session(conn, tenant_id="demo", user_id="steward")["session_id"]
        row = audit.write_audit(
            conn, tenant_id="demo", session_id=sid, principal="steward", kind="write", sql_text="x"
        )
        issued = repo.store_confirm_token(
            conn,
            tenant_id="demo",
            session_id=sid,
            sql_text="UPDATE ...",
            preview_hash="r" * 64,
            purpose="restore",
            audit_id=row["audit_id"],
        )
        tok = repo.consume_confirm_token(
            conn,
            issued.raw,
            session_id=sid,
            tenant_id="demo",
            purpose="restore",
            audit_id=row["audit_id"],
        )
        assert str(tok["audit_id"]) == str(row["audit_id"])
        assert audit.get_audit(conn, row["audit_id"])["kind"] == "write"
        assert audit.restore_of(conn, row["audit_id"]) is None
        audit.write_audit(
            conn,
            tenant_id="demo",
            session_id=sid,
            principal="steward",
            kind="restore",
            sql_text="undo",
            row_keys={"restores_audit_id": str(row["audit_id"])},
        )
        assert audit.restore_of(conn, row["audit_id"])["kind"] == "restore"


def test_messages_replay_in_insert_order(migrated) -> None:
    with connect() as conn:
        sid = repo.create_session(conn, tenant_id="demo", user_id="analyst")["session_id"]
        # Later inserts get earlier timestamps, so only `seq` ordering returns insert order.
        for i in range(5):
            conn.execute(
                "INSERT INTO messages (session_id, tenant_id, role, body, created_at) "
                "VALUES (%s, 'demo', 'tool', %s, now() - make_interval(secs => %s))",
                (sid, Jsonb({"content": str(i)}), i),
            )
        conn.commit()
        assert [m["body"]["content"] for m in repo.list_messages(conn, sid)] == list("01234")


def test_audit_write_and_latest(migrated) -> None:
    with connect() as conn:
        session = repo.create_session(conn, tenant_id="demo", user_id="steward")
        sid = session["session_id"]
        audit.write_audit(
            conn,
            tenant_id="demo",
            session_id=sid,
            principal="steward",
            kind="write",
            sql_text="UPDATE mart.dim_promotion SET status='approved' WHERE promo_id=17",
            rowcount=1,
            before_snapshot_id="1",
            after_snapshot_id="2",
            table_name="dim_promotion",
            row_keys={"promo_id": 17},
            llm_provider="ollama",
            llm_model="qwen3-coder:30b",
        )
        latest = audit.latest_write_for_session(conn, sid)
        assert latest is not None
        assert latest["kind"] == "write"
        assert latest["before_snapshot_id"] == "1"


def test_glossary_and_allow_list_seeded(migrated) -> None:
    with connect() as conn:
        terms = repo.list_glossary(conn, "demo")
        ids = {t["term_id"] for t in terms}
        assert "margin" in ids
        assert "weeks_of_supply" in ids
        allow = repo.list_allow_list(conn, "demo")
        cols = {(r["table_name"], r["column_name"]) for r in allow}
        assert ("dim_promotion", "status") in cols
        assert ("dim_promotion", "owner") in cols
