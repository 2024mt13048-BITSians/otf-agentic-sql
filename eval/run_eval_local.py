"""`make eval-local` — the E1–E8 conversations against live Ollama; writes a scenario matrix.

    python -m eval.run_eval_local [--only e1,e5,e8] [--reembed]

Same scripted user turns and expectations as the mock gate (`eval/conversations.py`), but the
model is the real local LLM, so SQL is model-generated (or glossary-template) and checked by
policy + catalog validation + golden fingerprints. Per scenario it records: clarify asked,
results produced / expected, fingerprint matches, glossary used, policy outcomes (tool error
codes), seconds per turn, and strict pass/fail. Reports go to eval/reports/.

Informational, not the merge gate: CPU inference is slow and model behaviour is not
deterministic. Exit code 0 when the run completed, even if scenarios missed.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "eval" / "reports"


def _answer(outcomes: list[Any]) -> dict[str, Any] | None:
    """Value match of the final answer: the last turn that expects a golden result."""
    from eval.conversations import answer_match

    final = [o for o in outcomes if o.turn.fingerprint]
    if not final:
        return None
    last = final[-1]
    if last.result is None:
        return {"found": 0, "total": None, "ok": False}
    try:
        found, total = answer_match(last.result["sql"], last.turn.fingerprint)
    except Exception as exc:  # noqa: BLE001 — model SQL that no longer runs scores 0
        return {"found": 0, "total": None, "ok": False, "error": str(exc)[:200]}
    return {"found": found, "total": total, "ok": bool(total) and found >= 0.9 * total}


def _row(conv: Any, sid: str, outcomes: list[Any], expected: dict[str, Any] | None) -> dict[str, Any]:
    from eval.conversations import problems, tool_errors

    want_results = [o for o in outcomes if o.turn.expect == "result"]
    want_fp = [o for o in outcomes if o.turn.fingerprint]
    fp_ok = 0
    turn_notes = []
    for i, o in enumerate(outcomes):
        missed = problems(o, expected)
        if o.turn.fingerprint and o.result is not None and not any("fingerprint" in m for m in missed):
            fp_ok += 1
        turn_notes.append(
            {
                "turn": i + 1,
                "user": o.turn.text,
                "expect": o.turn.expect,
                "events": [n for n in o.names if n != "progress"],
                "tools": o.tools,
                "seconds": round(o.seconds, 1),
                "sql": (o.result or o.first("preview") or {}).get("sql"),
                "text": o.text[:400],
                "problems": missed,
            }
        )
    errors = tool_errors(sid)
    seconds = [o.seconds for o in outcomes]
    return {
        "id": conv.id,
        "title": conv.title,
        "session_id": sid,
        "clarify_asked": any("clarify" in o.names for o in outcomes),
        "results": f"{sum(o.result is not None for o in want_results)}/{len(want_results)}",
        "fingerprints": f"{fp_ok}/{len(want_fp)}" if want_fp else "—",
        "answer": _answer(outcomes),
        "search_called": any("search_semantics" in o.tools for o in outcomes),
        "policy": sorted(set(errors)) or ["none"],
        "sec_per_turn": round(sum(seconds) / len(seconds), 1),
        "sec_max": round(max(seconds), 1),
        "pass": all(not t["problems"] for t in turn_notes),
        "turns": turn_notes,
    }


def _markdown(meta: dict[str, Any], rows: list[dict[str, Any]]) -> str:
    out = [
        f"# eval-local — {meta['started']}",
        "",
        f"Model `{meta['model']}`{' (reasoning ' + meta['reasoning_effort'] + ')' if meta['reasoning_effort'] else ''} "
        f"via `{meta['base_url']}` · scale `{meta['scale']}` · "
        f"max tool rounds {meta['max_rounds']} · "
        f"{meta['passed']}/{len(rows)} scenarios strict-pass · "
        f"{meta['answers_ok']}/{meta['answers_scored']} final answers match golden values · "
        f"total {meta['minutes']} min",
        "",
        "Final answer = golden metric values found in the model's last answer (any column order or "
        "names, extra columns allowed, % ×100 accepted; ✓ at ≥ 90%). Strict pass also needs every "
        "turn's expected events, SQL markers and exact result fingerprint.",
        "",
        "| Scenario | Clarify asked | Results | Fingerprints | Final answer | search_semantics | Policy outcome | s/turn (max) | Strict pass |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        a = r["answer"]
        answer = "—" if a is None else f"{a['found']}/{a['total'] or '?'} {'✓' if a['ok'] else '✗'}"
        out.append(
            f"| {r['id']} {r['title']} | {'yes' if r['clarify_asked'] else 'no'} | {r['results']} | "
            f"{r['fingerprints']} | {answer} | {'yes' if r['search_called'] else 'no'} | "
            f"{', '.join(r['policy'])} | {r['sec_per_turn']} ({r['sec_max']}) | "
            f"{'PASS' if r['pass'] else 'miss'} |"
        )
    out += ["", "## Turn detail", ""]
    for r in rows:
        out.append(f"### {r['id']} — {r['title']}")
        for t in r["turns"]:
            out.append(f"- **T{t['turn']}** “{t['user']}” → {t['events']} in {t['seconds']}s; tools {t['tools']}")
            for p in t["problems"]:
                out.append(f"  - miss: {p}")
        out.append("")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", help="comma-separated scenario ids (default: all)")
    parser.add_argument("--reembed", action="store_true", help="rebuild the semantic index first")
    args = parser.parse_args(argv)

    os.environ.pop("MOCK_LLM", None)
    os.environ["LLM_PROVIDER"] = "ollama"
    os.environ.setdefault("LLM_TIMEOUT_SEC", "900")
    os.environ.setdefault("MAX_TOOL_ROUNDS", "10")

    from fastapi.testclient import TestClient

    from eval.conversations import BY_ID, CONVERSATIONS, play
    from eval.fingerprint import expected_for, seeded_scale
    from services.agent.llm.adapter import base_url, model, ollama_up
    from services.catalog.iceberg_catalog import current_version
    from services.control_api.main import app
    from services.control_store.db import connect
    from services.control_store.migrate import apply_migrations
    from services.control_store.seed_control import seed_control
    from services.semantic.index import rebuild
    from warehouse.demo_reset import demo_reset

    if not ollama_up():
        print(f"eval-local: Ollama not reachable at {base_url()} — start `ollama serve` (see docs/runbooks/llm-local.md)")
        return 1
    apply_migrations()
    seed_control("demo")
    with connect() as conn:
        stale = conn.execute(
            "SELECT count(*) AS n FROM semantic_chunks WHERE tenant_id = 'demo' AND catalog_version = %s",
            (current_version(),),
        ).fetchone()["n"] == 0
    if args.reembed or stale:
        print(f"eval-local: rebuilding semantic index … {rebuild('demo')}")

    picked = [BY_ID[i] for i in args.only.split(",")] if args.only else list(CONVERSATIONS)
    expected = expected_for(seeded_scale())
    client = TestClient(app)
    started = dt.datetime.now()
    rows = []
    for conv in picked:
        print(f"eval-local: {conv.id} {conv.title} …", flush=True)
        t0 = time.perf_counter()
        if conv.id == "e8":
            demo_reset()
        try:
            sid, outcomes = play(client, conv)
        finally:
            if conv.id == "e8":
                demo_reset()
        row = _row(conv, sid, outcomes, expected)
        rows.append(row)
        a = row["answer"]
        print(
            f"  {'PASS' if row['pass'] else 'miss'}  results {row['results']}  fingerprints {row['fingerprints']}  "
            f"answer {'—' if a is None else str(a['found']) + '/' + str(a['total'] or '?')}  "
            f"clarify={row['clarify_asked']}  {row['sec_per_turn']}s/turn  ({time.perf_counter() - t0:.0f}s)",
            flush=True,
        )
    minutes = round((dt.datetime.now() - started).total_seconds() / 60, 1)
    meta = {
        "started": started.isoformat(timespec="seconds"),
        "model": model(),
        "reasoning_effort": os.environ.get("LLM_REASONING_EFFORT", ""),
        "base_url": base_url(),
        "scale": seeded_scale(),
        "max_rounds": os.environ["MAX_TOOL_ROUNDS"],
        "passed": sum(r["pass"] for r in rows),
        "answers_ok": sum(bool(r["answer"] and r["answer"]["ok"]) for r in rows),
        "answers_scored": sum(r["answer"] is not None for r in rows),
        "minutes": minutes,
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    stem = REPORTS / f"eval-local-{started:%Y%m%d-%H%M}"
    stem.with_suffix(".json").write_text(json.dumps({"meta": meta, "scenarios": rows}, indent=2, default=str) + "\n")
    stem.with_suffix(".md").write_text(_markdown(meta, rows), encoding="utf-8")
    print(
        f"eval-local: {meta['passed']}/{len(rows)} strict-pass, {meta['answers_ok']}/{meta['answers_scored']} "
        f"final answers match, in {minutes} min → {stem.relative_to(ROOT)}.md"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
