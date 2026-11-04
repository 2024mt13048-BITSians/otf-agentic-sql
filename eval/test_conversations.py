"""E1–E8 mock conversations end to end through the HTTP API (MockLlm, Ollama may be stopped).

Each turn is checked for its expected event (clarify / result / preview / text), SQL shape,
narration, and — where the scenario defines one — the golden result fingerprint for the
seeded scale. E8 also confirms the write and undoes it, then checks the pre-image is back.
"""

from __future__ import annotations

import pytest

from eval.conversations import BY_ID, CONVERSATIONS, play, problems, tool_errors


def _promo(pid: int) -> dict:
    from services.execution.duckdb_exec import execute_read

    r = execute_read(f"SELECT * FROM mart.dim_promotion WHERE promo_id = {pid}")
    return dict(zip(r.columns, r.rows[0], strict=True))


@pytest.mark.parametrize("conv_id", [c.id for c in CONVERSATIONS if c.id != "e8"])
def test_read_conversation(client, expected, conv_id: str) -> None:
    conv = BY_ID[conv_id]
    sid, outcomes = play(client, conv)
    failures = [
        f"turn {i + 1} {out.turn.text!r}: {p}"
        for i, out in enumerate(outcomes)
        for p in problems(out, expected)
    ]
    assert not failures, "\n".join(failures)
    assert outcomes[0].tools[0] == "search_semantics", "glossary is consulted first"
    assert not [c for c in tool_errors(sid) if c != "UNSUPPORTED_INTENT"]


def test_e8_approve_confirm_undo_restores_preimage(client, expected, seed_promos) -> None:
    from services.control_store import audit
    from services.control_store.db import connect

    pre_image = _promo(17)
    sid, outcomes = play(client, BY_ID["e8"])
    failures = [p for out in outcomes for p in problems(out, expected)]
    assert not failures, "\n".join(failures)

    write, undo = outcomes
    assert write.posted["status"] == "committed"
    assert write.posted["before_snapshot_id"] != write.posted["after_snapshot_id"]
    assert undo.first("preview")["kind"] == "restore"
    assert undo.posted["status"] == "restored"
    assert undo.posted["after_snapshot_id"] == write.posted["before_snapshot_id"]
    assert _promo(17) == pre_image

    import uuid

    with connect() as conn:
        restore_row = audit.restore_of(conn, uuid.UUID(write.posted["audit_id"]))
    assert restore_row["row_keys"]["rows"][0]["after"] == {"status": "draft"}
