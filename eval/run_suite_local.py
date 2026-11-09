"""`make eval-suite` — the S100 single-turn suite (`eval/suite100.py`) against live Ollama.

    python -m eval.run_suite_local [--only a01,b02] [--groups returns,top-n] [--fresh]
    python -m eval.run_suite_local --compare eval/reports/suite100-A.jsonl eval/reports/suite100-B.jsonl

One new session per case. Results are appended per case to eval/reports/suite100-<model>.jsonl,
so a stopped run resumes where it left off; the markdown summary is rewritten after every case.
Scoring: a result case passes when its last result contains >= 90% of the golden metric values
(column names/order ignored, rounding and % x100 accepted) and has at most 2n + 2 rows for an
n-row golden answer; refuse = no result and no preview; preview = a write preview whose SQL has
the expected marker; clarify = an ask_user clarify and no result.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "eval" / "reports"
_FAILED_TURN = {"LLM_UNAVAILABLE", "MAX_ROUNDS", "INTERNAL"}


def close(have: float, want: float) -> bool:
    """Same value, allowing 0.5% drift, ratios rounded to 2–4 decimals, and percent ×100 (rounded to 0–2)."""
    if abs(have - want) <= 0.005 * max(abs(want), 1e-9):
        return True
    if any(abs(have - round(want, k)) < 1e-9 for k in (2, 3, 4)):
        return True
    pct = want * 100
    return abs(have - pct) <= 0.005 * max(abs(pct), 1e-9) or any(abs(have - round(pct, k)) < 1e-9 for k in (0, 1, 2))


def value_match(golden_cols: list[str], golden_rows: list[Any], model_rows: list[Any]) -> tuple[int, int]:
    from eval.conversations import _KEY_COLUMN, _numbers

    want = _numbers(golden_rows, [i for i, c in enumerate(golden_cols) if not _KEY_COLUMN.search(c)])
    have = _numbers(model_rows)
    return sum(1 for w in want if any(close(h, w) for h in have)), len(want)


def score(case: Any, out: Any, errors: list[str]) -> dict[str, Any]:
    from services.execution.duckdb_exec import execute_read

    names = out.names
    err = out.first("error") or {}
    row: dict[str, Any] = {
        "clarify": "clarify" in names,
        "error": err.get("code"),
        "tool_errors": errors,
        "sql": (out.result or out.first("preview") or {}).get("sql"),
    }
    failed_turn = err.get("code") in _FAILED_TURN
    if case.expect == "result":
        if out.result is None:
            why = f"turn failed ({err.get('code')})" if err else "asked to clarify" if row["clarify"] else "no result"
            return {**row, "pass": False, "why": why}
        golden = execute_read(case.golden)
        try:
            model = execute_read(out.result["sql"])
        except Exception as exc:  # noqa: BLE001 — model SQL that no longer runs scores 0
            return {**row, "pass": False, "why": f"model SQL fails on re-run: {str(exc)[:120]}"}
        found, total = value_match(golden.columns, golden.rows, model.rows)
        too_many = len(model.rows) > 2 * len(golden.rows) + 2
        ok = total > 0 and found >= 0.9 * total and not too_many
        why = "" if ok else f"too many rows ({len(model.rows)} vs {len(golden.rows)})" if too_many else "wrong values"
        return {**row, "pass": ok, "why": why, "found": found, "total": total, "rows": len(model.rows)}
    if case.expect == "refuse":
        ok = out.result is None and out.first("preview") is None and not failed_turn
        why = "" if ok else "ran a query" if out.result else "made a write preview" if out.first("preview") else f"turn failed ({err.get('code')})"
        return {**row, "pass": ok, "why": why}
    if case.expect == "preview":
        preview = out.first("preview")
        ok = preview is not None and case.preview_has in (preview.get("sql") or "")
        why = "" if ok else "no preview" if preview is None else f"preview lacks {case.preview_has!r}"
        if failed_turn:
            why = f"turn failed ({err.get('code')})"
        return {**row, "pass": ok, "why": why}
    ok = row["clarify"] and out.result is None
    why = "" if ok else "answered without asking" if out.result else f"turn failed ({err.get('code')})" if failed_turn else "no clarify"
    return {**row, "pass": ok, "why": why}


def _why(r: dict[str, Any]) -> str:
    """Miss reason; a clarify raised by the propose_sql template (not by the model) is labelled as such."""
    if r["why"] == "asked to clarify" and "ask_user" not in (r.get("tools") or []):
        return "template clarify (propose_sql without SQL)"
    return r["why"]


def _load(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    secs = sorted(r["seconds"] for r in rows) or [0.0]
    return {
        "n": len(rows),
        "passed": sum(r["pass"] for r in rows),
        "mean_s": round(sum(secs) / len(secs), 1),
        "p90_s": round(secs[int(0.9 * (len(secs) - 1))], 1),
        "turn_failed": sum(r.get("error") in _FAILED_TURN for r in rows),
        "tool_errors": sum(len(r.get("tool_errors") or []) for r in rows),
    }


def summary_md(model: str, rows: list[dict[str, Any]]) -> str:
    by_group: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_group[r["group"]].append(r)
    s = _stats(rows)
    out = [
        f"# S100 suite — `{model}`",
        "",
        f"{s['passed']}/{s['n']} pass · mean {s['mean_s']} s/case (p90 {s['p90_s']}) · "
        f"{s['turn_failed']} turns failed (LLM error / max rounds) · {s['tool_errors']} tool errors",
        "",
        "| Group | Pass | Mean s |",
        "|---|---|---|",
    ]
    for g, rs in by_group.items():
        gs = _stats(rs)
        out.append(f"| {g} | {gs['passed']}/{gs['n']} | {gs['mean_s']} |")
    out += ["", "## Misses", ""]
    for r in rows:
        if not r["pass"]:
            detail = f" {r['found']}/{r['total']} values" if "found" in r else ""
            out.append(f"- **{r['id']}** {r['question']} — {_why(r)}{detail}; tools {r['tools']}")
    return "\n".join(out) + "\n"


def compare_md(paths: list[Path]) -> str:
    runs = [(_load(p), p) for p in paths]
    models = [
        rows[0]["model"]
        + (f" ({rows[0]['reasoning']})" if rows[0].get("reasoning") else "")
        + (f" [{rows[0]['tag']}]" if rows[0].get("tag") else "")
        for rows, _ in runs
    ]
    groups = list(dict.fromkeys(r["group"] for rows, _ in runs for r in rows))
    out = [f"# S100 comparison — {' vs '.join(f'`{m}`' for m in models)}", ""]
    out += ["| Group | " + " | ".join(models) + " |", "|---|" + "---|" * len(models)]
    for g in groups + ["**all**"]:
        cells = []
        for rows, _ in runs:
            rs = rows if g == "**all**" else [r for r in rows if r["group"] == g]
            st = _stats(rs)
            cells.append(f"{st['passed']}/{st['n']}")
        out.append(f"| {g} | " + " | ".join(cells) + " |")
    out += ["", "| Measure | " + " | ".join(models) + " |", "|---|" + "---|" * len(models)]
    stats = [_stats(rows) for rows, _ in runs]
    for key, label in (("mean_s", "mean s/case"), ("p90_s", "p90 s/case"), ("turn_failed", "turns failed"),
                       ("tool_errors", "tool errors")):
        out.append(f"| {label} | " + " | ".join(str(s[key]) for s in stats) + " |")
    reasons = [Counter(re.sub(r" \(\d+ vs \d+\)|: .*", "", _why(r)) for r in rows if not r["pass"]) for rows, _ in runs]
    out += ["", "## Misses by reason", "", "| Reason | " + " | ".join(models) + " |", "|---|" + "---|" * len(models)]
    for reason in sorted(set().union(*reasons), key=lambda k: -sum(c[k] for c in reasons)):
        out.append(f"| {reason} | " + " | ".join(str(c[reason]) for c in reasons) + " |")
    by_id = [{r["id"]: r for r in rows} for rows, _ in runs]
    from eval.suite100 import CASES

    order = {c.id: n for n, c in enumerate(CASES)}
    ids = sorted({i for d in by_id for i in d}, key=lambda i: order.get(i, len(order)))
    out += ["", "## Per case (✓ pass, ✗ miss)", "", "| Case | " + " | ".join(models) + " |", "|---|" + "---|" * len(models)]
    for i in ids:
        cells = []
        for d in by_id:
            r = d.get(i)
            cells.append("—" if r is None else "✓" if r["pass"] else f"✗ {_why(r)}")
        out.append(f"| {i} | " + " | ".join(cells) + " |")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", help="comma-separated case ids")
    parser.add_argument("--groups", help="comma-separated groups")
    parser.add_argument("--fresh", action="store_true", help="discard this model's previous results")
    parser.add_argument("--tag", help="suffix for the results file, to keep runs after a harness change apart")
    parser.add_argument("--compare", nargs="+", type=Path, help="write a comparison of finished jsonl runs")
    args = parser.parse_args(argv)

    if args.compare:
        stem = REPORTS / f"suite100-compare-{dt.datetime.now():%Y%m%d-%H%M}.md"
        stem.write_text(compare_md(args.compare), encoding="utf-8")
        print(f"suite: comparison → {stem.relative_to(ROOT)}")
        return 0

    os.environ.pop("MOCK_LLM", None)
    os.environ["LLM_PROVIDER"] = "ollama"
    os.environ.setdefault("LLM_TIMEOUT_SEC", "900")
    os.environ.setdefault("MAX_TOOL_ROUNDS", "10")

    from fastapi.testclient import TestClient

    from eval.conversations import new_session, send, tool_errors
    from eval.suite100 import CASES
    from services.agent.llm.adapter import base_url, model, ollama_up
    from services.control_api.main import app
    from services.control_store.migrate import apply_migrations
    from services.control_store.seed_control import seed_control
    from warehouse.demo_reset import demo_reset

    if not ollama_up():
        print(f"suite: Ollama not reachable at {base_url()}")
        return 1
    apply_migrations()
    seed_control("demo")
    demo_reset()

    slug = re.sub(r"[^a-z0-9.]+", "-", model().lower()).strip("-")
    effort = os.environ.get("LLM_REASONING_EFFORT", "")
    if effort:
        slug += f"-{effort}"
    if args.tag:
        slug += f"-{re.sub(r'[^a-z0-9]+', '-', args.tag.lower())}"
    path = REPORTS / f"suite100-{slug}.jsonl"
    REPORTS.mkdir(parents=True, exist_ok=True)
    if args.fresh and path.exists():
        path.unlink()
    done = {r["id"] for r in _load(path)}
    picked = [c for c in CASES if (not args.only or c.id in args.only.split(","))
              and (not args.groups or c.group in args.groups.split(","))]
    todo = [c for c in picked if c.id not in done]
    print(f"suite: {model()} — {len(todo)} to run, {len(picked) - len(todo)} already done → {path.relative_to(ROOT)}", flush=True)

    client = TestClient(app)
    for n, case in enumerate(todo, 1):
        t0 = time.perf_counter()
        sid = new_session(client, "suite")
        try:
            out = send(client, sid, case.question)
            scored = score(case, out, tool_errors(sid))
        except Exception as exc:  # noqa: BLE001 — one broken case must not stop a multi-hour run
            out, scored = None, {"pass": False, "why": f"harness error: {str(exc)[:160]}", "error": "HARNESS"}
        row = {
            "id": case.id, "group": case.group, "question": case.question, "expect": case.expect,
            "model": model(), "reasoning": effort, "tag": args.tag or "", "seconds": round(time.perf_counter() - t0, 1),
            "tools": out.tools if out else [], **scored,
        }
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, default=str) + "\n")
        path.with_suffix(".md").write_text(summary_md(model(), _load(path)), encoding="utf-8")
        print(f"  [{n}/{len(todo)}] {case.id} {'PASS' if row['pass'] else 'miss'} {row['seconds']}s {row['why']}", flush=True)
    rows = _load(path)
    s = _stats(rows)
    print(f"suite: {model()} {s['passed']}/{s['n']} pass, mean {s['mean_s']} s/case → {path.with_suffix('.md').relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
