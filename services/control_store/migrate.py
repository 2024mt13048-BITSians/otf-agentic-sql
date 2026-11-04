"""Apply control-plane SQL migrations."""

from __future__ import annotations

from pathlib import Path

from services.control_store.db import connect

MIGRATIONS = Path(__file__).resolve().parent / "migrations"


def _split_sql(script: str) -> list[str]:
    """Split DDL script into statements (POC: no procedures / dollar-quotes)."""
    stmts: list[str] = []
    buf: list[str] = []
    for line in script.splitlines():
        stripped = line.strip()
        if stripped.startswith("--"):
            continue
        buf.append(line)
        if stripped.endswith(";"):
            stmt = "\n".join(buf).strip()
            if stmt:
                stmts.append(stmt)
            buf = []
    trailing = "\n".join(buf).strip()
    if trailing:
        stmts.append(trailing)
    return stmts


def apply_migrations() -> None:
    files = sorted(MIGRATIONS.glob("*.sql"))
    if not files:
        raise SystemExit(f"no migrations in {MIGRATIONS}")
    with connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
              filename TEXT PRIMARY KEY,
              applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
        conn.commit()
        for path in files:
            done = conn.execute(
                "SELECT 1 FROM schema_migrations WHERE filename = %s",
                (path.name,),
            ).fetchone()
            if done:
                print(f"skip {path.name}")
                continue
            for stmt in _split_sql(path.read_text(encoding="utf-8")):
                conn.execute(stmt)
            conn.execute(
                "INSERT INTO schema_migrations (filename) VALUES (%s)",
                (path.name,),
            )
            conn.commit()
            print(f"applied {path.name}")


def main() -> int:
    apply_migrations()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
