"""Rehearse docs/runbooks/demo-script.md turn by turn (MockLlm) so the script cannot drift."""

from __future__ import annotations

import re
from pathlib import Path

from eval.conversations import new_session, send, tool_errors

SCRIPT = Path(__file__).resolve().parents[1] / "docs" / "runbooks" / "demo-script.md"


def _scene(scene: str) -> list[str]:
    """The backticked chat inputs of one scene, in order."""
    text = SCRIPT.read_text(encoding="utf-8")
    body = text.split(f"## {scene}", 1)[1].split("\n## ", 1)[0]
    found = []
    for line in body.splitlines():
        m = re.match(r"^\| (?:\(optional\) )?(?:Type )?`([^`]+)`", line)
        if m:
            found.append(m.group(1))
    return found


def test_scene1_e1(client, expected) -> None:
    from eval.conversations import result_fingerprint
    from eval.fingerprint import matches

    turns = _scene("Scene 1")
    assert len(turns) == 4
    sid = new_session(client, "analyst")
    first, second, third, fourth = (send(client, sid, t) for t in turns)
    assert "clarify" in first.names
    assert matches(result_fingerprint(second.result["sql"]), expected["e1"])
    assert second.result["rows"][0][0] == "Books"
    assert third.result["sql"] == second.result["sql"]
    assert "fiscal_quarter = 3" in fourth.text


def test_scene2_e5_guard(client, expected) -> None:
    turns = _scene("Scene 2")
    assert len(turns) == 4
    sid = new_session(client, "planner")
    ask, as_of, trap, why = (send(client, sid, t) for t in turns)
    assert "clarify" in ask.names
    assert {r[0] for r in as_of.result["rows"]} == {"East", "West"}
    assert "result" not in trap.names and "SEMI_ADDITIVE_SUM" in trap.text
    assert "semi-additive" in why.text
    assert tool_errors(sid) == ["SEMI_ADDITIVE_SUM"]


def test_scene3_e8_write_and_undo(client, seed_promos) -> None:
    from services.execution.duckdb_exec import execute_read

    turns = _scene("Scene 3")
    assert turns == ["Approve the Winter Clearance markdown", "Undo that", "Approve all drafts"]
    sid = new_session(client, "steward")

    preview = send(client, sid, turns[0]).first("preview")
    assert preview["rowcount"] == 1 and "promo_id = 17" in preview["sql"]
    assert client.post(f"/v1/sessions/{sid}/confirm", json={"confirm_token": preview["confirm_token"]}).json()[
        "status"
    ] == "committed"

    restore = send(client, sid, turns[1]).first("preview")
    assert restore["kind"] == "restore" and restore["mode"] == "rollback"
    r = client.post(f"/v1/sessions/{sid}/restore", json={"confirm_token": restore["confirm_token"]})
    assert r.json()["status"] == "restored"
    status = execute_read("SELECT status FROM mart.dim_promotion WHERE promo_id = 17").rows[0][0]
    assert status == "draft"

    bulk = send(client, sid, turns[2])
    assert "preview" not in bulk.names and "one promotion at a time" in bulk.text
