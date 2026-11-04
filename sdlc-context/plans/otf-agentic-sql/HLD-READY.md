# HLD readiness — otf-agentic-sql

Checklist mapped to what `/sdlc-generate-hld` actually consumes. Use this in the next session.

## Present (do not re-ask)

| HLD input | Where |
|-----------|--------|
| Feature slug | `otf-agentic-sql` |
| Product goals / non-goals | `README.md`, ADR 0001 |
| Eval / UX-by-scenario | `scenarios/enterprise-retail-e1-e8.md` (primary); `scenarios/README.md` archive |
| Architecture + diagrams source | `architecture.md` |
| Component names + code anchors | `architecture.md` §2 |
| Contract index (tools + HTTP) | `architecture.md` §6 |
| Recovery/restore outline | `architecture.md` §7 |
| UI architecture | `architecture.md` §5 |
| Tech summary + TPT candidates | `architecture.md` §11, ADR 0003 |
| Shared-state consumers | `architecture.md` §3 |
| Stable requirement IDs | `requirements-scorecard.md` |
| Related ADRs | `decisions/0001`, `0002`, `0003` |
| Implementation phases | `plan.md` |
| LLM dual-runtime + automation | `llm-and-automation.md` |
| Enterprise data strategy (TPC-DS) | `data-strategy.md`, ADR 0004 |
| Existing HLD collision | **1** — `generated-docs/hld/otf-agentic-sql/HLD.md` (Draft 2026-09-03) |

## Ask once at HLD start (skill-mandated)

- **Which epic tracks this work?** → **`none`** (answered 2026-09-03). Internal POC for author + manager; **omit** the `**Jira**:` line in HLD.

## Locked for HLD (2026-09-03)

- **LLM:** Ollama only for POC (`LLM_PROVIDER=ollama`); no cloud LLM in the demo path.
- **Tracking:** no Jira epic.
- **Domain lean:** enterprise retail / TPC-DS (ADR 0004) — confirm when generating HLD if not already.

## Explicit TBD (HLD should record, not block)

- UX mock links — none
- Authors / emails / approval names (use your name + manager as informal reviewers)
- Concrete QPS / p95 — N/A; not an SLO
- Cloud cost estimates — N/A (local Ollama + Compose)
- Deployment: local-first Compose + host Ollama (mode A/B air-gapped-capable)
- Paired LLD path — `generated-docs/lld/otf-agentic-sql/LLD.md` (**Draft**, 2026-09-03)

## Gaps closed in this pack (were v1.1 open)

| Former open item | Default now |
|------------------|-------------|
| Demo write allow-list | `architecture.md` §9 |
| Soft-delete vs UPDATE | Hard UPDATE/MERGE (ADR 0003) |
| MinIO vs cloud bucket | MinIO (ADR 0003) |
| S5 annotation writes | Still none (read-only) |
| Iceberg-only duration | All of v1 (Delta/Hudi post-v1) |

## Gaps still for LLD (not HLD)

- DDL, OpenAPI/tool JSON schemas, error catalogs
- Confirm-token crypto, RLS policies, embedding model name
- Exact Iceberg catalog type (filesystem vs REST)
- Metric names/queries (HLD states observability *goals* only)

## Suggested HLD prompt

```text
Feature slug: otf-agentic-sql
Write generated-docs/hld/otf-agentic-sql/HLD.md
Use architecture.md, sdlc-context/plans/otf-agentic-sql/ (scorecard, plan, llm-and-automation.md),
decisions/0001–0003, README.md, scenarios/README.md.
No existing HLD. Greenfield — target code anchors from architecture.md.
Scorecard is local (no Confluence). Epic: **none** (omit Jira line).
LLM for POC: **Ollama only**.
```
