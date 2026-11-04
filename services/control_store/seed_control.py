"""Load glossary + write_allow_list from warehouse seed sidecars into Postgres."""

from __future__ import annotations

import json
import os
from pathlib import Path

from services.control_store.db import connect
from services.control_store.repo import upsert_allow_list, upsert_glossary_term

ROOT = Path(__file__).resolve().parents[2]
SEED_STATE = ROOT / "warehouse" / ".seed_state"
SEED_DATA = ROOT / "warehouse" / "seed_data"


def _load_json(name: str) -> list | dict:
    for base in (SEED_STATE, SEED_DATA):
        path = base / name
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    raise FileNotFoundError(f"{name} not found under {SEED_STATE} or {SEED_DATA}")


def seed_control(tenant_id: str | None = None) -> None:
    tenant = tenant_id or os.environ.get("TENANT_ID_DEFAULT", "demo")
    glossary = _load_json("glossary.json")
    allow = _load_json("write_allow_list.json")
    with connect() as conn:
        for term in glossary:
            upsert_glossary_term(
                conn,
                tenant_id=tenant,
                term_id=term["term_id"],
                term=term["term"],
                definition=term["definition"],
                sql_fragment=term.get("sql_fragment"),
                tables=term.get("tables"),
            )
        for row in allow:
            allowed = None
            if row.get("allowed_from") or row.get("allowed_to"):
                allowed = {
                    "from": row.get("allowed_from"),
                    "to": row.get("allowed_to"),
                    "require_keyed_predicate": row.get("require_keyed_predicate"),
                    "key_column": row.get("key_column"),
                }
            upsert_allow_list(
                conn,
                tenant_id=row.get("tenant_id", tenant),
                table_name=row["table_name"],
                column_name=row["column_name"],
                allowed_values=allowed,
            )
    print(f"control seed: glossary={len(glossary)} allow_list={len(allow)} tenant={tenant}")


def main() -> int:
    seed_control()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
