# ADR 0003 — v1 engineering defaults (HLD input)

**Status:** Accepted  
**Date:** 2026-08-19  
**Accepted:** 2026-09-03 (manager POC alignment)  
**Related:** [ADR 0001](0001-product-direction.md) (product), [ADR 0002](0002-freeze-v1.md) (freeze), [ADR 0004](0004-enterprise-data-poc.md)

## Context

ADR 0001 locked product direction. The v1.1 backlog still listed engineering forks that would block a complete HLD: object store, write style, demo allow-list, Iceberg-only duration, S5 writes. Manager review of the internal POC locked local Ollama and on-prem-style Compose.

## Decisions

1. **Deployment mode:** **Local-first** for the POC. The assistant, Postgres, MinIO, DuckDB, Iceberg warehouse, and **Ollama** run on one machine (Compose + host Ollama). Cloud LLM is optional later, not the POC default. Multi-tenant **cloud SaaS** is a later topology swap (engine, IAM, object store), not a v1 runtime.
2. **Object store:** MinIO (S3 API) on the developer machine. Not a cloud bucket for v1.
3. **Query engine:** DuckDB + Iceberg. Spark is not the default path.
4. **Mutations:** Hard `UPDATE`/`MERGE` on allow-listed columns. No soft-delete rows for “not interested.”
5. **POC write allow-list:** `dim_promotion.status` (`draft`→`approved`) and `dim_promotion.owner` (see ADR 0004 / enterprise scenarios). Personal-table allow-lists from early architecture drafts are demoted with S1–S7.
6. **Format:** Iceberg for the entire v1 implementation. Delta/Hudi stay post-v1 (catalog abstraction can be an interface with one impl).
7. **Vectors:** pgvector in the control Postgres. Rebuildable from glossary + catalog.
8. **Catalog ops:** pyiceberg against a warehouse root (filesystem/S3); REST catalog optional later, not a v1 blocker.
9. **LLM (POC default):** **Ollama only** for the internal POC (manager demo). One agent adapter remains OpenAI-compatible HTTP so a cloud URL can be swapped later without a fork. Default: `LLM_PROVIDER=ollama`. See [llm-and-automation.md](../sdlc-context/plans/otf-agentic-sql/llm-and-automation.md).
10. **Ollama models:** **`qwen3-coder:30b`** when RAM allows; **`qwen2.5-coder:7b`** (or `qwen3:8b`) on 16 GB class machines; embeddings **`nomic-embed-text`**. Tags re-verified at implementation.
11. **Automation:** Every implementation phase has a **deterministic CI gate** (no LLM). Conversation eval against live Ollama is optional. Mock LLM is the merge gate.

## Consequences

- Compose topology is local: API, UI, Postgres, MinIO + host Ollama.
- Eval data never requires cloud credentials.
- HLD TPT list: DuckDB, pyiceberg, MinIO, Postgres/pgvector, **Ollama (required for POC)**, Qwen local weights.
- Tracking: **no Jira epic** — internal POC for author + manager only.
- Undo uses Iceberg snapshot rollback keyed from audit.

## If superseded

Record the replacement in HLD Key design decisions and mark this ADR Superseded; do not silently edit ADR 0001.
