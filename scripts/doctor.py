"""`make doctor` — is this machine ready to demo?

Checks Postgres + migrations, control seed, MinIO + Iceberg mart, seed scale + golden
fingerprints, the semantic index, and (unless MOCK_LLM=1) Ollama models + embedding dim.
Prints one line per check and exits 1 if any check FAILs. WARN does not fail the run.
"""

from __future__ import annotations

import io
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

EXPECTED_TABLES = {
    "dim_date", "dim_store", "dim_item", "dim_customer", "dim_promotion", "dim_warehouse",
    "fact_store_sales", "fact_store_returns", "fact_inventory",
}

Result = tuple[str, str]  # (PASS|WARN|FAIL|SKIP, detail)


def postgres() -> Result:
    from services.control_store.db import connect
    from services.control_store.migrate import MIGRATIONS

    with connect() as conn:
        applied = {r["filename"] for r in conn.execute("SELECT filename FROM schema_migrations")}
    missing = sorted(p.name for p in MIGRATIONS.glob("*.sql") if p.name not in applied)
    if missing:
        return "FAIL", f"migrations not applied: {missing} — run `make migrate`"
    return "PASS", f"{len(applied)} migrations applied"


def control_seed() -> Result:
    from services.control_store.db import connect
    from services.control_store.repo import list_allow_list, list_glossary

    with connect() as conn:
        terms = list_glossary(conn, "demo")
        allow = list_allow_list(conn, "demo")
    if not terms or not allow:
        return "FAIL", f"glossary={len(terms)} allow_list={len(allow)} — run `make seed-control`"
    if not any(t["term_id"] == "margin" and t.get("sql_fragment") for t in terms):
        return "FAIL", "glossary term `margin` has no sql_fragment"
    return "PASS", f"glossary={len(terms)} terms, allow_list={len(allow)} rules (tenant demo)"


def minio() -> Result:
    import httpx

    endpoint = os.environ.get("MINIO_ENDPOINT", "http://127.0.0.1:9000").rstrip("/")
    r = httpx.get(endpoint + "/minio/health/live", timeout=3.0)
    if r.status_code != 200:
        return "FAIL", f"{endpoint} health {r.status_code}"
    return "PASS", endpoint


def mart() -> Result:
    from services.catalog.iceberg_catalog import current_version, list_tables, load_catalog

    names = {t.name.split(".", 1)[1] for t in list_tables("mart")}
    missing = sorted(EXPECTED_TABLES - names)
    if missing:
        return "FAIL", f"mart tables missing: {missing} — run `make seed-sf1` (or `make seed`)"
    sales = load_catalog().load_table("mart.fact_store_sales").current_snapshot()
    rows = sales.summary.get("total-records") if sales and sales.summary else "?"
    return "PASS", f"{len(names)} tables, fact_store_sales={rows} rows, catalog_version={current_version()}"


def goldens() -> Result:
    from eval.fingerprint import check, seeded_scale

    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = check()
    last = buf.getvalue().strip().splitlines()[-1] if buf.getvalue().strip() else ""
    if rc != 0:
        return "FAIL", f"scale={seeded_scale()}: {last}"
    return "PASS", last


def promotions() -> Result:
    from warehouse.demo_reset import seed_snapshot_id
    from services.catalog.iceberg_catalog import load_catalog

    current = load_catalog().load_table("mart.dim_promotion").current_snapshot()
    seed = seed_snapshot_id()
    if current and seed is not None and current.snapshot_id != seed:
        return "WARN", "dim_promotion moved since seed — `make demo-reset` before a demo"
    return "PASS", "dim_promotion at seed snapshot"


def semantic_index() -> Result:
    from services.catalog.iceberg_catalog import current_version
    from services.control_store.db import connect
    from services.semantic.embed import EMBED_DIM

    with connect() as conn:
        rows = conn.execute(
            "SELECT kind, catalog_version, vector_dims(embedding) AS dim, count(*) AS n "
            "FROM semantic_chunks WHERE tenant_id = 'demo' GROUP BY 1, 2, 3"
        ).fetchall()
    if not rows:
        return "WARN", "semantic index empty — run `make embed` (mock mode searches the glossary)"
    dims = {r["dim"] for r in rows}
    if dims != {EMBED_DIM}:
        return "FAIL", f"embedding dims {sorted(dims)} != {EMBED_DIM}"
    versions = {r["catalog_version"] for r in rows}
    total = sum(r["n"] for r in rows)
    if versions != {current_version()}:
        return "WARN", f"{total} chunks tagged {sorted(versions)}; catalog is {current_version()} — re-run `make embed`"
    return "PASS", f"{total} chunks, dim {EMBED_DIM}, current catalog_version"


def ollama() -> Result:
    import httpx

    from services.agent.llm.adapter import base_url, is_mock_mode, model
    from services.semantic.embed import EMBED_DIM, embed_one, embedding_model

    if is_mock_mode():
        return "SKIP", "MOCK_LLM=1 — scripted MockLlm, Ollama not used"
    root = base_url()[:-3] if base_url().endswith("/v1") else base_url()
    try:
        tags = httpx.get(root + "/api/tags", timeout=3.0).json().get("models", [])
    except Exception as exc:  # noqa: BLE001
        return "FAIL", f"Ollama not reachable at {root} ({type(exc).__name__}) — `ollama serve`"
    have = {t.get("name") for t in tags} | {t.get("model") for t in tags}

    def pulled(name: str) -> bool:
        return name in have or f"{name}:latest" in have

    missing = [m for m in (model(), embedding_model()) if not pulled(m)]
    if missing:
        return "FAIL", f"models not pulled: {missing} — `ollama pull <model>`"
    dim = len(embed_one("doctor ping"))
    if dim != EMBED_DIM:
        return "FAIL", f"{embedding_model()} returned dim {dim}, expected {EMBED_DIM}"
    return "PASS", f"{root}: {model()} + {embedding_model()} (dim {dim})"


CHECKS: list[tuple[str, Callable[[], Result]]] = [
    ("postgres + migrations", postgres),
    ("control seed", control_seed),
    ("minio", minio),
    ("iceberg mart", mart),
    ("seed scale + goldens", goldens),
    ("promotions (demo state)", promotions),
    ("semantic index", semantic_index),
    ("ollama + embeddings", ollama),
]


def main() -> int:
    failed = 0
    for name, fn in CHECKS:
        try:
            status, detail = fn()
        except Exception as exc:  # noqa: BLE001
            status, detail = "FAIL", f"{type(exc).__name__}: {exc}"
        failed += status == "FAIL"
        print(f"  {status:<4}  {name:<26} {detail}")
    print(f"doctor: {'FAILED' if failed else 'OK'} ({failed} failing)")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
