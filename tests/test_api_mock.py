"""Phase 5 mock agent + API smoke."""

from __future__ import annotations

import json
import os
import uuid

import pytest
from fastapi.testclient import TestClient

os.environ["MOCK_LLM"] = "1"
os.environ.setdefault(
    "POSTGRES_DSN",
    "postgresql://otf:otf_dev_change_me@127.0.0.1:5432/otf_control",
)
os.environ.setdefault("LLM_PROVIDER", "mock")

from services.control_store.migrate import apply_migrations
from services.control_store.seed_control import seed_control
from services.control_api.main import app


@pytest.fixture(scope="module")
def client():
    try:
        apply_migrations()
        seed_control("demo")
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"postgres: {exc}")
    return TestClient(app)


def test_health_ok_with_mock(client) -> None:
    r = client.get("/v1/health")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["llm_provider"] in {"mock", "ollama"}


def _tools_called(text: str) -> list[str]:
    tools = []
    for block in text.split("\n\n"):
        lines = block.strip().splitlines()
        if lines and lines[0] == "event: progress" and len(lines) > 1:
            data = json.loads(lines[1][len("data:"):])
            if data.get("stage") == "tool":
                tools.append(data["name"])
    return tools


def _turn(client, sid: str, text: str) -> str:
    with client.stream("POST", f"/v1/sessions/{sid}/turns", json={"text": text}) as r:
        assert r.status_code == 200
        return "".join(r.iter_text())


def test_mock_e1_turn_streams_result(client) -> None:
    s = client.post("/v1/sessions", json={"tenant_id": "demo", "user_id": "a"}).json()
    sid = s["session_id"]
    first = _turn(client, sid, "Which categories hurt margin this fiscal quarter?")
    assert _tools_called(first) == ["search_semantics", "propose_sql"]
    assert "event: clarify" in first
    assert "event: result" not in first

    second = _turn(client, sid, "Fiscal Q3 2001, all banners")
    assert _tools_called(second) == ["search_semantics", "propose_sql", "execute_read"]
    assert "event: result" in second
    assert "event: error" not in second
    assert "event: done" in second


def test_mock_e8_narration_omits_confirm_token() -> None:
    from services.agent.llm.adapter import MockLlm

    messages = [
        {"role": "user", "content": "Approve the Winter Clearance markdown"},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [{"id": "w", "type": "function", "function": {"name": "propose_write"}}],
        },
        {
            "role": "tool",
            "tool_call_id": "w",
            "content": json.dumps({"confirm_token": "SECRET-TOKEN", "nl": "Approve promo 17."}),
        },
    ]
    reply = MockLlm().complete(messages)
    assert reply.content and "SECRET-TOKEN" not in reply.content


def test_mock_e8_preview_and_confirm(client, seed_promos) -> None:
    s = client.post("/v1/sessions", json={"tenant_id": "demo", "user_id": "steward"}).json()
    sid = s["session_id"]
    body = _turn(client, sid, "Approve the Winter Clearance markdown")
    assert "event: preview" in body
    token = None
    for block in body.split("\n\n"):
        if "event: preview" in block:
            for line in block.split("\n"):
                if line.startswith("data:"):
                    data = json.loads(line[5:].strip())
                    token = data.get("confirm_token")
    assert token
    c = client.post(f"/v1/sessions/{sid}/confirm", json={"confirm_token": token})
    assert c.status_code == 200, c.text
    assert c.json()["status"] == "committed"
    # reuse → 409
    c2 = client.post(f"/v1/sessions/{sid}/confirm", json={"confirm_token": token})
    assert c2.status_code == 409


def test_execute_write_not_in_tool_schemas() -> None:
    from services.agent.tools.registry import tool_schemas

    names = [t["function"]["name"] for t in tool_schemas()]
    assert "execute_write" not in names
