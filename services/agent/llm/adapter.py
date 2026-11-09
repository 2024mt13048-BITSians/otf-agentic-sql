"""Ollama OpenAI-compatible LLM adapter (+ mock for CI)."""

from __future__ import annotations

import json
import os
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from services.agent.llm import mock_script

# Golden SQL is a test fixture: only MockLlm may read it (never the runtime tool path).
GOLDEN = Path(__file__).resolve().parents[3] / "eval" / "golden"


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LlmResponse:
    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)
    raw: dict[str, Any] | None = None


class LlmError(RuntimeError):
    pass


def provider() -> str:
    return os.environ.get("LLM_PROVIDER", "ollama").lower()


def base_url() -> str:
    return os.environ.get("LLM_BASE_URL", "http://127.0.0.1:11434/v1").rstrip("/")


def model() -> str:
    return os.environ.get("LLM_MODEL", "qwen3-coder:30b")


def ollama_up(timeout: float = 3.0) -> bool:
    try:
        root = base_url()
        if root.endswith("/v1"):
            health = root[:-3] + "/api/tags"
        else:
            health = "http://127.0.0.1:11434/api/tags"
        r = httpx.get(health, timeout=timeout)
        return r.status_code == 200
    except Exception:  # noqa: BLE001
        return False


def is_mock_mode() -> bool:
    """CI / scripted-demo mode: no Ollama calls for chat or embeddings."""
    return provider() in {"mock", "test"} or os.environ.get("MOCK_LLM", "").lower() in {
        "1",
        "true",
        "yes",
    }


def llm_identity() -> tuple[str, str]:
    """(provider, model) recorded on audit rows."""
    if is_mock_mode():
        return "mock", "mock-llm"
    return provider(), model()


def _turn_tail(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    """Latest user text and the messages produced after it in this turn."""
    for i in range(len(messages) - 1, -1, -1):
        if messages[i].get("role") == "user":
            return str(messages[i].get("content") or ""), messages[i + 1 :]
    return "", []


def _tool_results(window: list[dict[str, Any]], names_from: list[dict[str, Any]]) -> list[tuple[str | None, Any]]:
    names = {
        tc.get("id"): (tc.get("function") or {}).get("name")
        for m in names_from
        if m.get("role") == "assistant"
        for tc in m.get("tool_calls") or []
    }
    out: list[tuple[str | None, Any]] = []
    for m in window:
        if m.get("role") != "tool":
            continue
        raw = m.get("content")
        try:
            data = json.loads(raw) if isinstance(raw, str) else raw
        except json.JSONDecodeError:
            data = raw
        out.append((names.get(m.get("tool_call_id")), data))
    return out


def _last_tool_result(tail: list[dict[str, Any]]) -> tuple[str | None, Any]:
    results = _tool_results(tail, tail)
    return results[-1] if results else (None, None)


def _previous_result(messages: list[dict[str, Any]]) -> Any:
    """Last tool result before the latest user message (replayed history), else None."""
    last_user = max((i for i, m in enumerate(messages) if m.get("role") == "user"), default=-1)
    results = _tool_results(messages[:last_user], messages[:last_user]) if last_user > 0 else []
    return results[-1][1] if results else None


def _follows_clarify_or_result(messages: list[dict[str, Any]]) -> bool:
    """True when the previous turn ended on a clarify or a query result (replayed history)."""
    data = _previous_result(messages)
    return isinstance(data, dict) and ("clarify" in data or "rows" in data)


def _pending_clarify(messages: list[dict[str, Any]]) -> bool:
    data = _previous_result(messages)
    return isinstance(data, dict) and "clarify" in data


def _pending_write_clarify(messages: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Args of the previous turn's `propose_write` if it ended on a clarify, else None."""
    last_user = max((i for i, m in enumerate(messages) if m.get("role") == "user"), default=-1)
    before = messages[:last_user] if last_user > 0 else []
    tools = [m for m in before if m.get("role") == "tool"]
    if not tools:
        return None
    last = tools[-1]
    call = next(
        (
            tc
            for m in before
            if m.get("role") == "assistant"
            for tc in m.get("tool_calls") or []
            if tc.get("id") == last.get("tool_call_id")
        ),
        None,
    )
    if not call or (call.get("function") or {}).get("name") != "propose_write":
        return None
    try:
        data = json.loads(last.get("content") or "")
        args = json.loads((call.get("function") or {}).get("arguments") or "{}")
    except json.JSONDecodeError:
        return None
    return args if isinstance(data, dict) and "clarify" in data and isinstance(args, dict) else None


_WRITE = re.compile(r"\b(approve|owner|assign|reassign)\b")
_UNDO = re.compile(r"\b(undo|restore|revert)\b")


def _user_texts(messages: list[dict[str, Any]]) -> list[tuple[int, str]]:
    return [(i, str(m.get("content") or "")) for i, m in enumerate(messages) if m.get("role") == "user"]


def _active_scenario(messages: list[dict[str, Any]]) -> tuple[mock_script.Scenario, str] | None:
    """(scenario, its user turns so far, lower-cased) when the latest turn starts or continues one."""
    users = _user_texts(messages)
    if not users:
        return None
    current: mock_script.Scenario | None = None
    start = -1
    for i, text in users:
        lower = text.lower()
        if _WRITE.search(lower) or _UNDO.search(lower) or "margin" in lower:
            current = None
            continue
        found = mock_script.match(lower)
        if found:
            current, start = found, i
    latest = users[-1][0]
    if current is None or (start != latest and not _follows_clarify_or_result(messages)):
        return None
    return current, "\n".join(t.lower() for i, t in users if i >= start)


def _last_sql(messages: list[dict[str, Any]]) -> str | None:
    for name, data in reversed(_tool_results(messages, messages)):
        if name == "execute_read" and isinstance(data, dict) and data.get("rows") is not None:
            return data.get("sql")
    return None


def _narrate(data: dict[str, Any], lower: str, note: str | None) -> str:
    pct = "percent" in lower or "%" in lower

    def fmt(v: Any) -> str:
        if pct and isinstance(v, float) and -10 < v < 10:
            return f"{v * 100:.2f}%"
        return f"{v:,.4f}" if isinstance(v, float) else str(v)

    rows = data.get("rows") or []
    lines = [", ".join(fmt(v) for v in row) for row in rows[:5]]
    head = ", ".join(data.get("columns") or [])
    body = "\n".join([head, *lines]) if lines else "(no rows)"
    tail = f"\n{note}" if note else ""
    return f"Here is the result ({data.get('rowcount')} rows).\n{body}{tail}"


class MockLlm:
    """Scripted tool calls for CI — never calls Ollama.

    Reads: search_semantics → (ask_user | propose_sql) → execute_read → narrate. E1 uses the
    glossary template (`propose_sql` without `sql`); E2–E7 pass their reference SQL as
    model-supplied `sql` after the scenario's one clarification (`mock_script.SCENARIOS`).
    Writes: propose_write with the user text as intent; "undo" → restore_write. Adversarial
    asks (DDL, PII columns, SUM of inventory) are sent to the tools so policy refuses them.
    Golden SQL is read only here.
    """

    def __init__(self) -> None:
        self._n = 0

    @staticmethod
    def _id(kind: str) -> str:
        # Unique across turns: replayed history maps tool results to calls by id.
        return f"call_{kind}_{uuid.uuid4().hex[:8]}"

    @staticmethod
    def _call(call_id: str, name: str, arguments: dict[str, Any]) -> LlmResponse:
        return LlmResponse(
            content=None,
            tool_calls=[ToolCall(id=call_id, name=name, arguments=arguments)],
        )

    @staticmethod
    def _preview_reply(data: Any, what: str) -> LlmResponse:
        if not isinstance(data, dict):
            return LlmResponse(content=f"I could not prepare that {what}.")
        if data.get("confirm_token"):
            return LlmResponse(
                content=f"Preview ready: {data.get('nl')} Confirm in the UI to apply it."
            )
        if data.get("message"):
            return LlmResponse(content=str(data["message"]))
        return LlmResponse(content=f"I could not prepare that {what}.")

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> LlmResponse:
        self._n += 1
        user_text, tail = _turn_tail(messages)
        lower = user_text.lower()
        last_tool, data = _last_tool_result(tail)

        if last_tool == "search_semantics":
            if mock_script.WHY.search(lower):
                hits = data.get("hits") if isinstance(data, dict) else None
                texts = [str(h.get("text")) for h in hits or []]
                hit = next((t for t in texts if "on_hand" in t.lower()), texts[0] if texts else None)
                return LlmResponse(content=mock_script.why_semi_additive(hit))
            scenario = _active_scenario(messages)
            if scenario is None:
                return self._call(self._id("sql"), "propose_sql", {"intent": user_text})
            sc, so_far = scenario
            if not sc.ready(so_far):
                return self._call(self._id("ask"), "ask_user", {"questions": [sc.question]})
            reference = (GOLDEN / f"{sc.name}.sql").read_text(encoding="utf-8")
            return self._call(
                self._id("sql"), "propose_sql", {"intent": user_text, "sql": sc.build(reference, so_far)}
            )
        if last_tool == "propose_sql":
            if isinstance(data, dict) and data.get("sql"):
                return self._call(self._id("exec"), "execute_read", {"sql": data["sql"]})
            reason = data.get("message") if isinstance(data, dict) else None
            return LlmResponse(content=f"I could not build SQL for that question. {reason or ''}".strip())
        if last_tool == "execute_read":
            if not isinstance(data, dict):
                return LlmResponse(content="The query result could not be read.")
            if data.get("error"):
                return LlmResponse(content=f"The query was refused: {data['error']}. {data.get('message', '')}".strip())
            scenario = _active_scenario(messages)
            return LlmResponse(content=_narrate(data, lower, scenario[0].note if scenario else None))
        if last_tool == "propose_write":
            return self._preview_reply(data, "change")
        if last_tool == "restore_write":
            return self._preview_reply(data, "undo")
        if last_tool is not None:
            return LlmResponse(content=f"The {last_tool} step finished.")

        pending = _pending_write_clarify(messages)
        if pending is not None:
            earlier = str(pending.get("intent") or "")
            reply = user_text.strip()
            args = (
                {"intent": earlier, "promo_id": int(reply)}
                if reply.isdigit()
                else {"intent": f"{earlier} {reply}".strip()}
            )
            return self._call(self._id("write"), "propose_write", args)
        if _UNDO.search(lower):
            return self._call(self._id("restore"), "restore_write", {})
        if _WRITE.search(lower):
            return self._call(self._id("write"), "propose_write", {"intent": user_text})
        if mock_script.SHOW_SQL.search(lower):
            sql = _last_sql(messages)
            return LlmResponse(
                content=f"This is the validated SQL I ran:\n\n{sql}"
                if sql
                else "I have not run any SQL in this session yet."
            )
        if mock_script.WHY.search(lower):
            query = f"{user_text} on_hand_qty" if mock_script.INVENTORY.search(lower) else user_text
            return self._call(self._id("search"), "search_semantics", {"query": query, "k": 4})
        if mock_script.DDL.search(lower):
            return self._call(self._id("exec"), "execute_read", {"sql": mock_script.ddl_sql(lower)})
        if mock_script.PII.search(lower):
            return self._call(
                self._id("sql"), "propose_sql", {"intent": user_text, "sql": mock_script.PII_SQL}
            )
        if mock_script.NAIVE_SUM.search(lower):
            return self._call(
                self._id("sql"),
                "propose_sql",
                {"intent": user_text, "sql": mock_script.naive_inventory_sum(lower)},
            )
        follows = _follows_clarify_or_result(messages)
        if (
            _active_scenario(messages) is not None
            or any(k in lower for k in ("margin", "categor", "sales", "revenue"))
            or (follows and (_pending_clarify(messages) or mock_script.RETAIL.search(lower)))
        ):
            return self._call(
                self._id("search"), "search_semantics", {"query": user_text, "k": 4}
            )
        if mock_script.RETAIL.search(lower):
            return self._call(
                self._id("ask"),
                "ask_user",
                {
                    "questions": [
                        {
                            "id": "clarify",
                            "prompt": "Please clarify fiscal vs calendar period and metric.",
                        }
                    ]
                },
            )
        return LlmResponse(content=mock_script.OUT_OF_DOMAIN)


class OllamaAdapter:
    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> LlmResponse:
        payload: dict[str, Any] = {
            "model": model(),
            "messages": messages,
            "stream": False,
        }
        if tools:
            payload["tools"] = tools
        # Reasoning models only (e.g. gpt-oss: low|medium|high); others may reject the field.
        if effort := os.environ.get("LLM_REASONING_EFFORT"):
            payload["reasoning_effort"] = effort
        try:
            with httpx.Client(timeout=float(os.environ.get("LLM_TIMEOUT_SEC", "180"))) as client:
                r = client.post(f"{base_url()}/chat/completions", json=payload)
        except httpx.HTTPError as exc:
            raise LlmError(f"ollama unreachable: {exc}") from exc
        if r.status_code >= 400:
            raise LlmError(f"ollama error {r.status_code}: {r.text[:300]}")
        data = r.json()
        msg = data["choices"][0]["message"]
        tool_calls: list[ToolCall] = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function") or {}
            args_raw = fn.get("arguments") or "{}"
            if isinstance(args_raw, str):
                try:
                    args = json.loads(args_raw)
                except json.JSONDecodeError:
                    args = {}
            else:
                args = args_raw
            tool_calls.append(
                ToolCall(
                    id=tc.get("id") or f"call_{uuid.uuid4().hex[:12]}",
                    name=fn.get("name") or "",
                    arguments=args if isinstance(args, dict) else {},
                )
            )
        return LlmResponse(content=msg.get("content"), tool_calls=tool_calls, raw=data)


def get_adapter() -> OllamaAdapter | MockLlm:
    if is_mock_mode():
        return MockLlm()
    if provider() != "ollama":
        raise LlmError("POC requires LLM_PROVIDER=ollama (or mock)")
    return OllamaAdapter()
