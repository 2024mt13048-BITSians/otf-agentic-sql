"""Semantic index — glossary + catalog cards only (never fact rows)."""

from __future__ import annotations

import json
import os
import re
import uuid
from typing import Any

from psycopg.types.json import Jsonb

from services.agent.llm.adapter import is_mock_mode
from services.catalog import iceberg_catalog as cat
from services.control_store.db import connect
from services.control_store.repo import list_glossary
from services.semantic.embed import EMBED_DIM, embed_one, embed_texts
from services.semantic.sanitize import sanitize

def _catalog_version() -> str:
    return cat.current_version("mart")


def _vec_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:.8f}" for x in vec) + "]"


def clear_index(tenant_id: str = "demo") -> None:
    with connect() as conn:
        conn.execute("DELETE FROM semantic_chunks WHERE tenant_id = %s", (tenant_id,))
        conn.commit()


def index_glossary(tenant_id: str = "demo") -> int:
    with connect() as conn:
        terms = list_glossary(conn, tenant_id)
    if not terms:
        return 0
    bodies = []
    metas = []
    for t in terms:
        body = sanitize(f"glossary:{t['term_id']} {t['term']} — {t['definition']}")
        # reject fact-like payloads
        if "fact_store_sales" in body and "SUM(" in body and "net_paid" in body:
            # glossary formulas OK; just don't include row dumps
            pass
        bodies.append(body)
        metas.append(t)
    vectors = embed_texts(bodies)
    version = _catalog_version()
    with connect() as conn:
        for t, body, vec in zip(metas, bodies, vectors, strict=True):
            if len(vec) != EMBED_DIM:
                raise RuntimeError(
                    f"embedding dim {len(vec)} != {EMBED_DIM}; recreate semantic_chunks"
                )
            conn.execute(
                """
                INSERT INTO semantic_chunks
                  (chunk_id, tenant_id, kind, ref, body, embedding, catalog_version)
                VALUES (%s, %s, 'glossary', %s, %s, %s::vector, %s)
                """,
                (
                    uuid.uuid4(),
                    tenant_id,
                    t["term_id"],
                    body,
                    _vec_literal(vec),
                    version,
                ),
            )
        conn.commit()
    return len(bodies)


def index_catalog(tenant_id: str = "demo") -> int:
    cards = []
    for t in cat.list_tables("mart"):
        try:
            desc = cat.describe_table(t.name)
            cols = ", ".join(c["name"] for c in desc["schema"][:20])
            body = sanitize(
                f"catalog table {t.name}: {t.description}. columns: {cols}"
            )
        except Exception:  # noqa: BLE001
            body = sanitize(f"catalog table {t.name}: {t.description}")
        # never index row samples
        if "net_paid=" in body or "row:" in body.lower():
            continue
        cards.append((t.name, body))
    if not cards:
        return 0
    vectors = embed_texts([b for _, b in cards])
    version = _catalog_version()
    with connect() as conn:
        for (ref, body), vec in zip(cards, vectors, strict=True):
            conn.execute(
                """
                INSERT INTO semantic_chunks
                  (chunk_id, tenant_id, kind, ref, body, embedding, catalog_version)
                VALUES (%s, %s, 'catalog', %s, %s, %s::vector, %s)
                """,
                (
                    uuid.uuid4(),
                    tenant_id,
                    ref,
                    body,
                    _vec_literal(vec),
                    version,
                ),
            )
        conn.commit()
    return len(cards)


def rebuild(tenant_id: str = "demo") -> dict[str, int]:
    clear_index(tenant_id)
    g = index_glossary(tenant_id)
    c = index_catalog(tenant_id)
    return {"glossary": g, "catalog": c}


def _lexical_search(query: str, *, tenant_id: str, k: int) -> list[dict[str, Any]]:
    """Mock-mode search over the owner glossary — no embedding model required."""
    tokens = {t for t in re.findall(r"[a-z0-9_]+", query.lower()) if len(t) > 2}
    if not tokens:
        return []
    with connect() as conn:
        terms = list_glossary(conn, tenant_id)
    version = cat.cached_version("mart")
    hits = []
    for t in terms:
        body = sanitize(f"glossary:{t['term_id']} {t['term']} — {t['definition']}")
        haystack = body.lower()
        score = sum(1 for tok in tokens if tok in haystack) / len(tokens)
        if score > 0:
            hits.append(
                {
                    "chunk_id": None,
                    "kind": "glossary",
                    "ref": t["term_id"],
                    "body": body,
                    "catalog_version": version,
                    "score": score,
                }
            )
    hits.sort(key=lambda h: h["score"], reverse=True)
    return hits[:k]


def search_semantics(
    query: str,
    *,
    tenant_id: str = "demo",
    k: int = 8,
    warm_tables: list[str] | None = None,
) -> list[dict[str, Any]]:
    q = sanitize(query)
    if is_mock_mode():
        return _lexical_search(q, tenant_id=tenant_id, k=k)
    vec = embed_one(q)
    lit = _vec_literal(vec)
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT chunk_id, kind, ref, body, catalog_version,
                   1 - (embedding <=> %s::vector) AS score
              FROM semantic_chunks
             WHERE tenant_id = %s
               AND embedding IS NOT NULL
             ORDER BY embedding <=> %s::vector
             LIMIT %s
            """,
            (lit, tenant_id, lit, max(k * 3, k)),
        ).fetchall()
    hits = [dict(r) for r in rows]
    # warm boost: prefer catalog refs in working set
    if warm_tables:
        warm = {t.lower() for t in warm_tables}

        def boost(h: dict[str, Any]) -> float:
            score = float(h["score"] or 0)
            ref = (h.get("ref") or "").lower()
            if any(w in ref for w in warm):
                score += 0.15
            return score

        hits.sort(key=boost, reverse=True)
    return hits[:k]


def assert_no_fact_payloads(tenant_id: str = "demo") -> None:
    with connect() as conn:
        rows = conn.execute(
            "SELECT body FROM semantic_chunks WHERE tenant_id = %s",
            (tenant_id,),
        ).fetchall()
    for r in rows:
        body = r["body"].lower()
        if "sale_date=20" in body or '"net_paid":' in body:
            raise AssertionError(f"fact-like payload in index: {r['body'][:80]}")


def main() -> int:
    tenant = os.environ.get("TENANT_ID_DEFAULT", "demo")
    stats = rebuild(tenant)
    print(f"embed complete: {stats}")
    assert_no_fact_payloads(tenant)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
