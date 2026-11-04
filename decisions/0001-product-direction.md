# ADR 0001 — Product direction for Personal Lake Assistant

**Status:** Accepted  
**Date:** 2026-08-19

## Context

We are designing an agentic assistant on Open Table Format metadata (Iceberg first) that turns conversation into SQL, optionally mutates allow-listed fields, and narrates results. We needed to lock tenancy, mutability, latency posture, and glossary ownership before deeper architecture work.

## Decisions

1. **Tenancy:** Build a **personal lake assistant** first. Structure identity, catalog namespaces, RAG indexes, and control-plane tables so a later multi-tenant SaaS is an extension (`tenant_id`), not a rewrite.
2. **Mutability:** v1 is **read-heavy with controlled writes**. Updates (e.g. meeting priority, subscription interest) require preview + explicit user confirmation and must hit data-owner **write allow-lists** with keyed predicates. No free-form DDL.
3. **Latency:** Not a hard SLO for personal v1. Prefer operational simplicity (DuckDB / Spark SQL). Surface progress in UX and document that SaaS can adopt interactive engines (Trino / StarRocks).
4. **Glossary:** The **data owner** curates business synonyms, metrics, and column semantics. The agent consumes glossary; it does not invent definitions in casual chat (unless the speaker is the owner in an owner workflow).

## Consequences

- Agent tools split into `execute_read` vs `propose_write` / `execute_write`.  
- Iceberg snapshots become part of the write audit story.  
- Eval suite (S1–S7) must cover both planning reads and confirm-gated writes.  
- SaaS work later focuses on isolation and faster engines, not redefining the agent loop.
