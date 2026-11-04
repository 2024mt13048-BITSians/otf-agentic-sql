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
        "glossary_used": any("search_semantics" in o.tools for o in outcomes),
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
        f"Model `{meta['model']}` via `{meta['base_url']}` · scale `{meta['scale']}` · "
        f"max tool rounds {meta['max_rounds']} · "
        f"{meta['passed']}/{len(rows)} scenarios strict-pass · total {meta['minutes']} min",
        "",
        "| Scenario | Clarify asked | Results | Fingerprints | Glossary used | Policy outcome | s/turn (max) | Strict pass |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        out.append(
            f"| {r['id']} {r['title']} | {'yes' if r['clarify_asked'] else 'no'} | {r['results']} | "
            f"{r['fingerprints']} | {'yes' if r['glossary_used'] else 'no'} | {', '.join(r['policy'])} | "
            f"{r['sec_per_turn']} ({r['sec_max']}) | {'PASS' if r['pass'] else 'miss'} |"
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
        print(
            f"  {'PASS' if row['pass'] else 'miss'}  results {row['results']}  fingerprints {row['fingerprints']}  "
            f"clarify={row['clarify_asked']}  {row['sec_per_turn']}s/turn  ({time.perf_counter() - t0:.0f}s)",
            flush=True,
        )
    minutes = round((dt.datetime.now() - started).total_seconds() / 60, 1)
    meta = {
        "started": started.isoformat(timespec="seconds"),
        "model": model(),
        "base_url": base_url(),
        "scale": seeded_scale(),
        "max_rounds": os.environ["MAX_TOOL_ROUNDS"],
        "passed": sum(r["pass"] for r in rows),
        "minutes": minutes,
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    stem = REPORTS / f"eval-local-{started:%Y%m%d-%H%M}"
    stem.with_suffix(".json").write_text(json.dumps({"meta": meta, "scenarios": rows}, indent=2, default=str) + "\n")
    stem.with_suffix(".md").write_text(_markdown(meta, rows), encoding="utf-8")
    print(f"eval-local: {meta['passed']}/{len(rows)} strict-pass in {minutes} min → {stem.relative_to(ROOT)}.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
