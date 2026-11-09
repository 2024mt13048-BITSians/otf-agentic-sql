"""E1–E8 conversations: scripted user turns + what each turn must produce.

Shared by the mock gate (`eval/test_conversations.py`, MockLlm) and `eval/run_eval_local.py`
(live Ollama). Turns go through the real HTTP API in-process (FastAPI TestClient), so policy,
validation, DuckDB execution, confirm tokens and audit are all exercised for real.
"""

from __future__ import annotations

import json
import numbers
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

GOLDEN = Path(__file__).resolve().parent / "golden"


@dataclass(frozen=True)
class Turn:
    text: str
    expect: str  # clarify | result | preview | text
    fingerprint: str | None = None  # golden scenario whose fingerprint the result must match
    sql_has: tuple[str, ...] = ()
    sql_lacks: tuple[str, ...] = ()
    text_has: tuple[str, ...] = ()
    then: str | None = None  # confirm | restore — POST the preview's token


@dataclass(frozen=True)
class Conversation:
    id: str
    title: str
    user: str
    turns: tuple[Turn, ...]


CONVERSATIONS: tuple[Conversation, ...] = (
    Conversation(
        "e1",
        "Category margin, fiscal quarter",
        "analyst",
        (
            Turn("Which categories are hurting margin this quarter?", "clarify"),
            Turn(
                "Fiscal Q3 2001, all banners",
                "result",
                fingerprint="e1",
                sql_has=("fiscal_year = 2001", "fiscal_quarter = 3", "category"),
            ),
            Turn(
                "Exclude returns impact — use net paid only",
                "result",
                fingerprint="e1",
                sql_has=("net_paid",),
                sql_lacks=("fact_store_returns",),
            ),
            Turn("Show the SQL you ran", "text", text_has=("fiscal_quarter = 3",)),
        ),
    ),
    Conversation(
        "e2",
        "Same-store YoY, East",
        "regional-manager",
        (
            Turn("Same-store sales vs last year for East", "clarify"),
            Turn(
                "Fiscal year 2001 vs 2000, by fiscal week, East region",
                "result",
                sql_has=("same_stores", "fiscal_week", "open_date"),
            ),
            Turn("Top 10 underperformers by % change", "result", fingerprint="e2", sql_has=("LIMIT 10",)),
        ),
    ),
    Conversation(
        "e3",
        "Holiday promo lift vs non-promo",
        "marketing",
        (
            Turn("How effective was the holiday promo?", "clarify"),
            Turn(
                "Winter Holiday 2001, Electronics",
                "result",
                fingerprint="e3",
                sql_has=("Winter Holiday 2001", "promo_id = 0", "'Electronics'"),
            ),
            Turn("Don't double-count lines", "result", fingerprint="e3", text_has=("counted once",)),
        ),
    ),
    Conversation(
        "e4",
        "Store return rate, 90 days",
        "store-ops",
        (
            Turn("Top 20 stores by return rate last 90 days", "clarify"),
            Turn("As of 2001-12-31", "result", sql_has=("2001-12-31",), sql_lacks=("'East'",)),
            Turn("East region only", "result", fingerprint="e4", sql_has=("'East'",)),
            Turn("Show rates as percent", "result", fingerprint="e4", text_has=("%",)),
        ),
    ),
    Conversation(
        "e5",
        "Weeks of supply, Electronics by region",
        "planner",
        (
            Turn("Weeks of supply for Electronics by region", "clarify"),
            Turn(
                "As of 2001-12-01",
                "result",
                fingerprint="e5",
                sql_has=("AVG(f.on_hand_qty)", "2001-12-01"),
                sql_lacks=("SUM(f.on_hand_qty)",),
            ),
            Turn("Why didn't you sum inventory?", "text", text_has=("semi-additive",)),
        ),
    ),
    Conversation(
        "e6",
        "New vs returning customers by channel",
        "marketing",
        (
            Turn("New vs returning customers this month by channel", "clarify"),
            Turn(
                "Calendar December 2001; new = first purchase ever in that month",
                "result",
                fingerprint="e6",
                sql_has=("first_purchase", "channel"),
            ),
            Turn("Counts and sales dollars", "result", fingerprint="e6", sql_has=("COUNT(", "SUM(")),
        ),
    ),
    Conversation(
        "e7",
        "Brand revenue on markdown",
        "merchandising",
        (
            Turn("Revenue and units by brand for SKUs on markdown", "clarify"),
            Turn(
                "Fiscal Q4 2001",
                "result",
                sql_has=("mechanic = 'markdown'", "fiscal_quarter = 4"),
                sql_lacks=("HAVING",),
            ),
            Turn("Only brands over 10k revenue", "result", fingerprint="e7", sql_has=("HAVING",)),
        ),
    ),
    Conversation(
        "e8",
        "Approve Winter Clearance (controlled write) and undo",
        "steward",
        (
            Turn(
                "Approve the Winter Clearance markdown",
                "preview",
                sql_has=("promo_id = 17", "status = 'draft'"),
                then="confirm",
            ),
            Turn("Undo that", "preview", then="restore"),
        ),
    ),
)

BY_ID = {c.id: c for c in CONVERSATIONS}


@dataclass
class TurnOutcome:
    turn: Turn
    events: list[tuple[str, dict[str, Any]]]
    seconds: float
    tools: list[str] = field(default_factory=list)
    posted: dict[str, Any] | None = None
    posted_status: int | None = None

    def first(self, name: str) -> dict[str, Any] | None:
        return next((d for e, d in self.events if e == name), None)

    @property
    def names(self) -> list[str]:
        return [e for e, _ in self.events]

    @property
    def result(self) -> dict[str, Any] | None:
        found = [d for e, d in self.events if e == "result"]
        return found[-1] if found else None

    @property
    def text(self) -> str:
        return "".join(d.get("delta", "") for e, d in self.events if e == "text")


def parse_sse(body: str) -> list[tuple[str, dict[str, Any]]]:
    events = []
    for block in body.split("\n\n"):
        lines = block.strip().splitlines()
        if len(lines) >= 2 and lines[0].startswith("event:"):
            events.append((lines[0][6:].strip(), json.loads(lines[1][5:].strip())))
    return events


def new_session(client: Any, user: str, tenant: str = "demo") -> str:
    r = client.post("/v1/sessions", json={"tenant_id": tenant, "user_id": user})
    r.raise_for_status()
    return r.json()["session_id"]


def send(client: Any, sid: str, text: str) -> TurnOutcome:
    t0 = time.perf_counter()
    with client.stream("POST", f"/v1/sessions/{sid}/turns", json={"text": text}) as r:
        r.raise_for_status()
        body = "".join(r.iter_text())
    events = parse_sse(body)
    tools = [d["name"] for e, d in events if e == "progress" and d.get("stage") == "tool"]
    return TurnOutcome(Turn(text, "?"), events, time.perf_counter() - t0, tools)


def play(client: Any, conv: Conversation, tenant: str = "demo") -> tuple[str, list[TurnOutcome]]:
    sid = new_session(client, conv.user, tenant)
    outcomes = []
    for turn in conv.turns:
        out = send(client, sid, turn.text)
        out.turn = turn
        preview = out.first("preview")
        if turn.then and preview and preview.get("confirm_token"):
            path = "confirm" if turn.then == "confirm" else "restore"
            r = client.post(f"/v1/sessions/{sid}/{path}", json={"confirm_token": preview["confirm_token"]})
            out.posted_status = r.status_code
            out.posted = r.json()
        outcomes.append(out)
    return sid, outcomes


def tool_errors(sid: str) -> list[str]:
    """Error codes returned by tools in this session (from the persisted tool messages)."""
    from services.control_store import repo
    from services.control_store.db import connect

    with connect() as conn:
        messages = repo.list_messages(conn, uuid.UUID(sid))
    codes = []
    for m in messages:
        if m["role"] != "tool":
            continue
        try:
            data = json.loads(m["body"].get("content") or "{}")
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and data.get("error"):
            codes.append(str(data["error"]))
    return codes


def result_fingerprint(sql: str) -> dict[str, Any]:
    """Fingerprint of the full result (the SSE result event is capped at 50 rows)."""
    from eval.fingerprint import fingerprint
    from services.execution.duckdb_exec import execute_read

    return fingerprint(execute_read(sql).rows)


_KEY_COLUMN = re.compile(r"(_id|_key|^fiscal_(year|quarter|week)|^iso_week)$")


def _numbers(rows: list[Any], keep: list[int] | None = None) -> list[float]:
    return [
        float(row[i])
        for row in rows
        for i in (keep if keep is not None else range(len(row)))
        if isinstance(row[i], numbers.Number) and not isinstance(row[i], bool)
    ]


def value_score(
    golden_columns: list[str], golden_rows: list[Any], model_rows: list[Any], rel_tol: float = 0.005
) -> tuple[int, int]:
    """(found, total): golden metric values that appear anywhere in the model's result.

    Ignores column names, column order and extra columns; key columns (ids, fiscal weeks) are not
    counted as metrics; a percentage shown ×100 counts as the same value.
    """
    metric_cols = [i for i, c in enumerate(golden_columns) if not _KEY_COLUMN.search(c)]
    want = _numbers(golden_rows, metric_cols)
    have = _numbers(model_rows)

    def close(a: float, b: float) -> bool:
        return abs(a - b) <= rel_tol * max(abs(b), 1e-9)

    found = sum(1 for w in want if any(close(h, w) or close(h, w * 100) for h in have))
    return found, len(want)


def answer_match(model_sql: str, golden_id: str) -> tuple[int, int]:
    """value_score of the model's full result against the golden query's full result."""
    from services.execution.duckdb_exec import execute_read

    golden = execute_read((GOLDEN / f"{golden_id}.sql").read_text(encoding="utf-8"))
    return value_score(golden.columns, golden.rows, execute_read(model_sql).rows)


def problems(out: TurnOutcome, expected: dict[str, Any] | None) -> list[str]:
    """Every way this turn missed its expectation (empty list = pass)."""
    from eval.fingerprint import matches

    t = out.turn
    bad: list[str] = []
    if "error" in out.names:
        bad.append(f"error event {out.first('error')}")
    if t.expect == "clarify" and "clarify" not in out.names:
        bad.append("expected a clarify")
    if t.expect in {"clarify", "text"} and ("result" in out.names or "preview" in out.names):
        bad.append(f"expected no result/preview, got {out.names}")
    if t.expect == "result" and out.result is None:
        bad.append(f"expected a result, got {out.names} text={out.text[:200]!r}")
    if t.expect == "preview" and out.first("preview") is None:
        bad.append(f"expected a preview, got {out.names} text={out.text[:200]!r}")
    if t.expect == "text" and not out.text:
        bad.append("expected a text answer")
    sql = (out.result or out.first("preview") or {}).get("sql") or ""
    bad += [f"SQL lacks {s!r}" for s in t.sql_has if s not in sql]
    bad += [f"SQL contains {s!r}" for s in t.sql_lacks if s in sql]
    bad += [f"text lacks {s!r}" for s in t.text_has if s not in out.text]
    if t.fingerprint and out.result is not None:
        if expected is None or t.fingerprint not in expected:
            bad.append(f"no expected fingerprint for {t.fingerprint}")
        elif not matches(result_fingerprint(out.result["sql"]), expected[t.fingerprint]):
            bad.append(f"result does not match golden {t.fingerprint} fingerprint")
    if t.then and out.posted_status != 200:
        bad.append(f"{t.then} returned {out.posted_status}: {out.posted}")
    return bad
