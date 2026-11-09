# ADR 0003 — Engineering defaults

**Status:** Accepted  
**Date:** 2026-08-19 (accepted 2026-09-03)  
**Related:** [ADR 0001](0001-product-direction.md), [ADR 0004](0004-enterprise-data-poc.md), [HLD](../design/HLD.md)

## Context

ADR 0001 fixed the product direction. A complete design still needed decisions on deployment, object store, engine, write style, allow-list, table format, vectors, catalog, LLM runtime and automation.

## Decisions

1. **Deployment:** local-first. The API, Postgres, MinIO, DuckDB, the Iceberg warehouse and **Ollama** run on one machine (Compose + host Ollama). A multi-tenant service is a later topology change (engine, identity, object store), not a v1 runtime.
2. **Object store:** MinIO (S3 API).
3. **Query engine:** DuckDB over Iceberg, in-process.
4. **Mutations:** hard `UPDATE` on allow-listed columns; no soft-delete rows.
5. **Write allow-list:** `dim_promotion.status` (`draft` → `approved`) and `dim_promotion.owner`.
6. **Format:** Iceberg only; Delta/Hudi are post-v1.
7. **Vectors:** pgvector in the control Postgres, rebuildable from glossary + catalog.
8. **Catalog:** pyiceberg against a warehouse root on MinIO; a REST catalog is optional later.
9. **LLM:** Ollama only, through one OpenAI-compatible adapter, so a remote URL needs no code fork. No silent cloud fallback.
10. **Models:** `qwen3-coder:30b` when RAM allows (`qwen2.5-coder:7b` on 16 GB machines); embeddings `nomic-embed-text`. `gpt-oss:20b` was evaluated later as an alternative ([evaluation](../evaluation.md)).
11. **Automation:** every phase has a deterministic gate with no LLM; the scripted mock model is the merge gate; live-model evaluation is optional.

## Consequences

- Evaluation never needs cloud credentials.
- Undo uses Iceberg snapshot rollback keyed from the audit log.
- Third-party components are listed in the [HLD §14](../design/HLD.md#14-third-party-components).
