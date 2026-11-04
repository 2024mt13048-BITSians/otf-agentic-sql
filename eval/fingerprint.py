"""Golden SQL result fingerprints per seed scale (no LLM).

    python -m eval.fingerprint --write [--scale tiny|sf1]   # expected/<scale>.json from in-memory generators
    python -m eval.fingerprint --check                      # live mart vs expected for its seeded scale

Both generators are deterministic, so the same golden SQL must return the same
rows at a given scale. A fingerprint is the row count plus a SHA-256 of the
sorted rows, with floats rounded to 6 dp. This absorbs normal parallel-sum
noise; a value sitting exactly on a rounding boundary could still flip.
Fingerprints detect drift — they do not prove the golden SQL is semantically right.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Callable

import duckdb
import pyarrow as pa

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "eval" / "golden"
EXPECTED_DIR = GOLDEN / "expected"
SCALE_FILE = ROOT / "warehouse" / ".seed_state" / "scale.txt"
SCENARIOS = ["e1", "e2", "e3", "e4", "e5", "e6", "e7"]


def seeded_scale() -> str | None:
    """Scale label written by `make seed` / `make seed-sf1` (e.g. `tiny`, `sf1`)."""
    try:
        return SCALE_FILE.read_text(encoding="utf-8").strip() or None
    except FileNotFoundError:
        return None


def golden_sql(name: str) -> str:
    return (GOLDEN / f"{name}.sql").read_text(encoding="utf-8")


def expected_for(scale: str | None) -> dict[str, Any] | None:
    if not scale:
        return None
    path = EXPECTED_DIR / f"{scale}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))["scenarios"]


def _norm(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 6) + 0.0  # + 0.0 folds -0.0 into 0.0
    return value


def fingerprint(rows: list[tuple[Any, ...]]) -> dict[str, Any]:
    norm = [[_norm(v) for v in row] for row in rows]
    canonical = sorted(json.dumps(r, default=str) for r in norm)
    digest = hashlib.sha256("\n".join(canonical).encode("utf-8")).hexdigest()
    # sample_row is order-independent so expected files do not churn on ORDER BY ties;
    # first_row (query order) is for human-readable diagnostics only and is not stored.
    return {
        "rowcount": len(rows),
        "sha256": digest,
        "sample_row": json.loads(canonical[0]) if canonical else None,
        "first_row": json.loads(json.dumps(norm[0], default=str)) if norm else None,
    }


def matches(actual: dict[str, Any], expected: dict[str, Any]) -> bool:
    return (actual["rowcount"], actual["sha256"]) == (expected["rowcount"], expected["sha256"])


def mart_from_tables(tables: dict[str, pa.Table]) -> duckdb.DuckDBPyConnection:
    """In-memory `mart.*` views over generator output, typed as the Iceberg seed writes them."""
    from warehouse.seed import SCHEMAS, _align

    con = duckdb.connect(database=":memory:")
    con.execute("CREATE SCHEMA mart;")
    for name, arrow in tables.items():
        con.register(f"_arrow_{name}", _align(arrow, SCHEMAS[name]))
        con.execute(f"CREATE VIEW mart.{name} AS SELECT * FROM _arrow_{name};")
    return con


def compute(con: duckdb.DuckDBPyConnection) -> dict[str, dict[str, Any]]:
    return {s: fingerprint(con.execute(golden_sql(s)).fetchall()) for s in SCENARIOS}


def _generators() -> dict[str, Callable[[], dict[str, pa.Table]]]:
    from warehouse.sf1_scale_mart import build_sf1_scale_tables
    from warehouse.tiny_mart import build_tiny_tables

    return {"tiny": build_tiny_tables, "sf1": build_sf1_scale_tables}


def write(scales: list[str]) -> None:
    EXPECTED_DIR.mkdir(parents=True, exist_ok=True)
    gens = _generators()
    for scale in scales:
        print(f"fingerprinting {scale} (in-memory generator) …")
        con = mart_from_tables(gens[scale]())
        try:
            computed = compute(con)
        finally:
            con.close()
        for fp in computed.values():
            fp.pop("first_row")
        payload = {"scale": scale, "scenarios": computed}
        out = EXPECTED_DIR / f"{scale}.json"
        out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"  wrote {out.relative_to(ROOT)}")


def check() -> int:
    from services.execution.duckdb_mart import connect_mart

    scale = seeded_scale()
    expected = expected_for(scale)
    if expected is None:
        print(f"no fingerprints for seeded scale {scale!r} — run `make golden-fingerprints`")
        return 2
    con = connect_mart()
    try:
        actual = compute(con)
    finally:
        con.close()
    bad = [s for s in SCENARIOS if not matches(actual[s], expected[s])]
    for s in SCENARIOS:
        print(f"  {s}: {'ok' if s not in bad else 'MISMATCH'}  first_row={actual[s]['first_row']}")
    print(f"scale={scale}: {len(SCENARIOS) - len(bad)}/{len(SCENARIOS)} golden fingerprints match")
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    parser.add_argument("--scale", choices=["tiny", "sf1"], action="append")
    args = parser.parse_args(argv)
    if args.write:
        write(args.scale or ["tiny", "sf1"])
        return 0
    return check()


if __name__ == "__main__":
    sys.exit(main())
