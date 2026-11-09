# ADR 0001 — Product direction

**Status:** Accepted; the domain (personal lake) is superseded by [ADR 0004](0004-enterprise-data-poc.md) — decisions 2–4 still hold  
**Date:** 2026-08-19

## Context

We are designing an agentic assistant on Open Table Format metadata (Iceberg first) that turns conversation into SQL, optionally mutates allow-listed fields, and narrates results. Tenancy, mutability, latency posture and glossary ownership had to be fixed before deeper architecture work.

## Decisions

1. **Tenancy:** start single-tenant (originally a personal lake). Identity, catalog namespaces, retrieval indexes and control-plane tables carry `tenant_id`, so multi-tenant use is an extension, not a rewrite.
2. **Mutability:** read-heavy with controlled writes. Updates require a preview and explicit user confirmation, and must hit data-owner **write allow-lists** with keyed predicates. No free-form DDL.
3. **Latency:** not a hard SLO. Prefer operational simplicity (DuckDB). Surface progress in the UX; interactive engines (Trino / StarRocks) are a later option.
4. **Glossary:** the **data owner** curates business synonyms, metrics and column semantics. The agent consumes the glossary; it does not invent definitions in chat.

## Consequences

- Agent tools split into reads (`execute_read`) and proposed writes (`propose_write`); committing a write is not an agent tool.
- Iceberg snapshots are part of the write audit and undo story.
- The evaluation suite must cover both reads and confirm-gated writes (now E1–E8, see ADR 0004).
