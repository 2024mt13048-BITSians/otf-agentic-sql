#!/usr/bin/env python3
"""Run a SQL file or inline SELECT against the seeded Iceberg mart (policy-gated).

Examples:
  .venv/bin/python scripts/query_mart.py --file eval/golden/e1.sql
  .venv/bin/python scripts/query_mart.py --sql "SELECT * FROM mart.dim_promotion"
  .venv/bin/python scripts/query_mart.py --scenario e1
  .venv/bin/python scripts/query_mart.py --list-scenarios
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services.execution.duckdb_exec import execute_read  # noqa: E402
from services.policy.sql_policy import PolicyDenied  # noqa: E402

GOLDEN = ROOT / "eval" / "golden"


def main() -> int:
    p = argparse.ArgumentParser(description="Query the otf-agentic-sql mart")
    p.add_argument("--sql", help="Inline SQL")
    p.add_argument("--file", type=Path, help="Path to .sql file")
    p.add_argument("--scenario", help="Golden id e1..e8_preview (read scenarios)")
    p.add_argument("--list-scenarios", action="store_true")
    p.add_argument("--csv", action="store_true", help="CSV output")
    args = p.parse_args()

    if args.list_scenarios:
        for path in sorted(GOLDEN.glob("*.sql")):
            if path.name.startswith("e8.sql"):
                print(f"{path.stem}  (WRITE — use confirm path / tests, not this CLI)")
            else:
                print(path.stem)
        return 0

    if args.scenario:
        path = GOLDEN / f"{args.scenario}.sql"
        if not path.is_file():
            print(f"unknown scenario file: {path}", file=sys.stderr)
            return 2
        sql = path.read_text(encoding="utf-8")
    elif args.file:
        sql = args.file.read_text(encoding="utf-8")
    elif args.sql:
        sql = args.sql
    else:
        p.print_help()
        return 2

    if sql.strip().upper().startswith("UPDATE"):
        print(
            "Refusing UPDATE in query CLI — use tests/test_policy_exec.py or Phase 5 confirm API.",
            file=sys.stderr,
        )
        return 2

    try:
        result = execute_read(sql)
    except PolicyDenied as exc:
        print(f"DENIED {exc.code}: {exc}", file=sys.stderr)
        return 1

    if args.csv:
        w = csv.writer(sys.stdout)
        w.writerow(result.columns)
        w.writerows(result.rows)
    else:
        print(f"-- {len(result.rows)} rows in {result.duration_ms} ms")
        print(f"-- SQL: {result.sql}")
        print(" | ".join(result.columns))
        print("-" * 60)
        for row in result.rows:
            print(" | ".join("" if v is None else str(v) for v in row))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
