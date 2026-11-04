# High-Level Design: otf-agentic-sql

**Feature slug**: `otf-agentic-sql`  
**Authors**: Venkata Jinka (author); manager (informal reviewer) — internal POC  
**Status**: Draft — 2026-09-03 · design pack updated for manager POC (E1–E8)  
**Production status**: Not in production — internal proof of concept only

### Document metadata

| Item | Value |
|------|-------|
| Related plan | `sdlc-context/plans/otf-agentic-sql/` |
| Primary codepaths | `apps/chat/`, `services/control_api/`, `services/agent/`, `services/semantic/`, `services/catalog/`, `services/policy/`, `services/execution/`, `services/control_store/`, `warehouse/`, `eval/` *(target anchors — greenfield)* |
| Paired LLD (expected) | `generated-docs/lld/otf-agentic-sql/LLD.md` |
| Related specs / ADRs | ADR 0001–0004; `architecture.md`; `data-strategy.md` |
| Existing HLDs found | 0 |
| Integration limitations | No Jira epic (internal POC — author + manager). Requirements scorecard is local (no Confluence). |

### Revision history

| Date | Author | Summary of change |
|------|--------|-------------------|
| 2026-09-03 | Venkata Jinka | Initial HLD draft from architecture pack + enterprise data strategy |

### Approvals

| Role | Approved by | Date | Comments |
|------|-------------|------|----------|
| Author | | | Internal POC |
| Manager (informal) | | | Reviewer audience |

---

## Background

Business users want **outcomes** (margin by category, same-store sales, promo lift, inventory weeks of supply), not schemas. Lakehouse table formats (Iceberg first) already solve “read the right files.” This POC builds an agent that sits **above** catalog + metadata, **calls** a query engine, and turns conversation into **validated SQL**, optional **confirm-gated writes**, and a clear narration of results.

**Audience:** the author and manager for an **internal POC** — not a multi-tenant SaaS launch. Tracking is local documents only (no Jira epic).

**Current state:** Product direction and an outline scenario suite were frozen as design baseline v1.0 (`README.md`, ADR 0001–0002). Post-freeze engineering chose local Compose, DuckDB + Iceberg, and an Ollama LLM. Stakeholder feedback then redirected the **primary story** to a broader **enterprise retail** domain with millions of synthetic rows (TPC-DS), clear business tables, and eight golden scenarios (E1–E8). The **agent platform** (four planes, glossary ownership, policy gate) is unchanged; the **warehouse and eval suite** are the enterprise pack.

**Document scope:** High-level architecture and detailed design at **boundary** depth. Full DDL, tool JSON schemas, and error catalogs belong in the paired LLD.

---

## Goals and non-goals

### Goals

- Demonstrate NL → clarify → grounded SQL → execute → narrate on an **enterprise retail mart** (TPC-DS-derived, business-named tables).
- Keep **truth in the engine + Iceberg**; use RAG only for semantics/discovery (BB-08).
- Enforce **write safety in server policy** (preview, confirm, allow-list, keyed predicate) — never in the model (BB-03, WB-POL-01).
- Run fully **on-prem style**: Compose + MinIO + Postgres + DuckDB + **Ollama** (no cloud LLM on the POC path).
- Prove scale narrative with **SF1** (multi-million fact rows) and optional **SF10**; validate with golden SQL + conversation eval (E1–E8).
- Keep `tenant_id` seams so a later SaaS topology does not rewrite the agent loop (BB-05, BB-25).

### Non-goals

- Multi-tenant SaaS isolation, Trino/StarRocks, Delta/Hudi in this POC.
- Production customer or Cohesity lake data.
- Banking / warehouse-ops domain packs as primary (future); personal-life scenarios demoted from primary eval.
- Hard latency SLOs; free-form DDL; running data pipelines from the agent.
- Formal org Jira/Confluence tracking for this POC.

---

## Related documents

| Document | Link / path |
|----------|-------------|
| Requirements scorecard | `sdlc-context/plans/otf-agentic-sql/requirements-scorecard.md` |
| Feature plan | `sdlc-context/plans/otf-agentic-sql/plan.md` |
| Architecture brief | `architecture.md` |
| Enterprise data strategy | `sdlc-context/plans/otf-agentic-sql/data-strategy.md` |
| LLM + automation | `sdlc-context/plans/otf-agentic-sql/llm-and-automation.md` |
| HLD readiness notes | `sdlc-context/plans/otf-agentic-sql/HLD-READY.md` |
| UX mocks | *none* — E1–E8 in `scenarios/enterprise-retail-e1-e8.md` are the UX contract |
| ADRs | `decisions/0001`–`0004` (**Accepted**) |
| Product freeze / outline | `README.md`, `scenarios/README.md` (S1–S7 **archive**) |

---

## Requirements

Authoritative blackbox and whitebox requirements:  
**[`sdlc-context/plans/otf-agentic-sql/requirements-scorecard.md`](../../../sdlc-context/plans/otf-agentic-sql/requirements-scorecard.md)**  
(Local scorecard — no Confluence. Do not paste body here.)

**POC eval overlay (ADR 0004 Accepted):** primary acceptance = **E1–E8** in `scenarios/enterprise-retail-e1-e8.md`. Scorecard BB-13/14/16–19 demoted to archive.

UX mocks: none.

---

## Traceability

| Requirement ID | Summary | Primary HLD section(s) |
|----------------|---------|------------------------|
| BB-01 | NL outcomes, not schema dumps | Architecture; Detailed Design — Agent |
| BB-02 | Reads default | Architecture — data movement; Policy |
| BB-03 | Confirm-gated writes | Key decisions; Write workflow; Policy |
| BB-04 | Owner glossary | Semantic; Technology summary |
| BB-05 | `tenant_id` seams | System context; Control store |
| BB-06 | Iceberg only | Technology summary; Deployment |
| BB-07 | Progress UX; no hard SLO | UI architecture; Checklist — Performance |
| BB-08 | RAG ≠ row data | Architecture; Semantic |
| BB-09 | Hybrid session scoping | Semantic |
| BB-10 | Audit + snapshot ids | Control store; Write workflow |
| BB-11 | User principal; LIMIT | Policy; Execution |
| BB-12 / E1–E8 | Eval contract (POC: E1–E8) | Test strategy; Warehouse |
| BB-15 / E1–E5,E7 | Retail analytics patterns | Data strategy (related); Read workflow |
| BB-20 | Working set visible | UI architecture |
| BB-21 | Glossary owner workflow | UI; Control API |
| BB-22 | Prompt-injection sanitization | Semantic; Security checklist |
| BB-23 | Catalog invalidation | Recovery; Semantic |
| BB-24 | Clarification over hallucinated joins | Agent |
| BB-25 | SaaS engine seams | Alternatives; Deployment |
| WB-UI-* / WB-API-* | Chat + Control API | UI; Control API component |
| WB-AG-* / WB-LLM-* | Agent + Ollama adapter | Agent; LLM |
| WB-SEM-* | Semantic / glossary | Semantic |
| WB-CAT-* / WB-EX-* / WB-POL-* | Catalog, execute, policy | Execution plane |
| WB-CTL-* | Control DB | Control store; Recovery |
| WB-WH-* / WB-EV-* | Warehouse + eval | Warehouse; Test strategy |

---

## Open questions

| Owner | Question | Impact if unresolved (S/M/L) | Target resolution |
|-------|----------|------------------------------|-------------------|
| Author | Confirm SF1 vs SF10 for first manager demo | M — disk/RAM for SF10 | Before seed load |
| Author | Filesystem vs REST Iceberg catalog | S — ops only | LLD |
| Author | Hand-rolled tool loop vs LangGraph-class | S — maintainability | LLD |
| Author | Accept ADR 0003 / 0004 formally (Proposed → Accepted) | S — doc hygiene | With HLD approval |
| — | Exact Ollama tags if upstream renames | S | Implementation Phase 5 |

---

## High Level Design

### Architecture

#### Diagram(s)

```mermaid
flowchart TB
  subgraph actors["Actors"]
    U[Business user / data steward]
  end
  subgraph system["System boundary — otf-agentic-sql POC"]
    UI[Chat UI]
    API[Control API]
    AG[Agent runtime]
    SEM[Semantic / glossary]
    CAT[Catalog connector]
    POL[Policy gate]
    ENG[DuckDB]
    CDB[(Postgres + pgvector)]
    OBJ[(MinIO)]
    ICE[Iceberg retail mart]
  end
  OLL[Ollama on host]

  U --> UI --> API --> AG
  AG --> SEM
  AG --> CAT
  AG --> POL
  POL --> ENG
  ENG --> ICE
  ICE --> OBJ
  CAT --> ICE
  SEM --> CDB
  AG --> CDB
  AG -.-> OLL
```

#### System context

| In scope | Out of scope |
|----------|----------------|
| One demo tenant (`tenant_id` present; value e.g. `personal` / `demo`) | Multi-tenant SaaS enforcement |
| TPC-DS-derived retail mart on Iceberg/MinIO | Production lakes, customer PII |
| DuckDB execution; Postgres control plane | Trino/StarRocks as primary |
| Ollama chat + embeddings | Cloud LLM on POC path |
| E1–E8 golden scenarios | Banking / DQ-ops as primary packs |
| Confirm-gated writes on tiny allow-list (`dim_promotion`) | Free DDL, pipeline runners |

**Actors:** business analyst (read/ask), data steward (glossary + rare write confirm), agent runtime, query engine. No external orchestrator in the retail POC path.

#### Data movement

User utterance enters Chat UI → Control API persists the turn → Agent loads working set, glossary, and skill tags → optional `search_semantics` / `describe_table` → optional `ask_user` → `propose_sql` validated against live mart schema → optional `explain_sql` → Policy gate → `execute_read` on DuckDB (LIMIT, timeout) over Iceberg (partition pruning) → results narrated; working set updated.

On mutation (E8): propose diff → preview `SELECT` → UI confirm → `execute_write` only with valid confirm token, allow-listed columns, UPDATE/MERGE, keyed predicate → Iceberg commit → audit stores before/after snapshot ids.

Embeddings and catalog cards live in Postgres/pgvector; **fact rows never enter RAG**.

### UI architecture changes

Not a micro-frontend. Single **local web chat** against Control API.

| Surface | Role |
|---------|------|
| Thread | Messages + structured clarifications |
| Working set | Tables + assumptions (grain, fiscal vs calendar) |
| Progress | planning / semantics / explain / scan / narrate |
| Write confirm | NL diff, SQL, table, row count; posts `confirm_token` only |
| Glossary admin | Owner import/forms — not casual chat edits |

**Backend vs UI:** SQL generation, policy, and execution stay on the server. UI never connects to DuckDB, MinIO, or Ollama (WB-UI-01).

### Technology summary

| Area | Choice | Rationale | Notes |
|------|--------|-----------|-------|
| Language | Python 3.12 | DuckDB, pyiceberg, tooling | |
| Control API | FastAPI | Streaming turns | |
| Chat UI | Lightweight web (e.g. HTMX) | No MFE tax | |
| Table format | Iceberg | Snapshots + engine-agnostic | ADR 0003 |
| Engine | DuckDB | Local POC; latency not SLO | |
| Object store | MinIO | S3 API on laptop | |
| Control DB | Postgres 16 + pgvector | Sessions, audit, glossary, embeddings | |
| Catalog | pyiceberg (filesystem first) | REST optional later | LLD |
| LLM | **Ollama** (`LLM_PROVIDER=ollama`) | Internal POC; no cloud model | ADR 0003 |
| Chat model | `qwen3-coder:30b` (or 7B/8B fallback) | SQL + tools | Re-verify tags |
| Embeddings | `nomic-embed-text` | Via Ollama | Rebuild on change |
| Data | TPC-DS SF1→SF10 | Enterprise scale, open | ADR 0004 |
| Eval | mock LLM (CI) + `eval-local` | Deterministic gates | |

### Key design decisions

| Decision | Options | Chosen | Consequences |
|----------|---------|--------|--------------|
| POC domain | Personal lake vs retail enterprise | **Retail TPC-DS mart + E1–E8** | Clear manager story; personal scenarios demoted |
| LLM | Cloud API vs Ollama | **Ollama only for POC** | No egress of prompts; VRAM/RAM bound quality |
| Truth vs RAG | Index facts vs metadata only | **Metadata/glossary only** | Correctness stays with SQL engine |
| Write safety | Model judgment vs server policy | **Server policy + confirm** | Weak local models cannot bypass allow-list |
| Deploy | Cloud SaaS vs local Compose | **Local-first Compose + host Ollama** | One-box bottlenecks; simple demo |
| Engine | Spark / Trino / DuckDB | **DuckDB** | Fine for SF1; SF10 needs careful predicates |
| Mutations | Soft-delete vs hard UPDATE | **Hard UPDATE/MERGE** | Iceberg snapshot undo |

### Decision Challenge and Validation

| Decision | Core Assumption | Challenge Attempt | Assumption Holds? | Risk Mitigation |
|----------|-----------------|-------------------|-------------------|-----------------|
| Policy in code, not LLM | Model cannot mint allow-list bypass | Malicious/confused tool args; prompt injection via comments | **Yes** if all writes go through `execute_write` + policy | No direct engine access from UI; sanitize glossary/comments (BB-22) |
| RAG without facts | Semantics suffice for SQL grounding | Ambiguous grain / missing metric → wrong SQL | **Partial** | Glossary + clarify; deepen on failure; golden SQL eval |
| DuckDB + SF1/SF10 | Laptop can demo “millions of rows” | Unpartitioned scans OOM/timeout | **Partial** | LIMIT; partition predicates; progress UX; SF10 optional |
| Ollama quality | Local coder model OK for E1–E8 | Weak tool JSON / bad joins | **Partial** | Mock CI gate; repair-once then `ask_user`; policy negatives 100% |
| Iceberg audit undo | Snapshot ids recover last write | Engine without rollback API | **Partial** | Prefer rollback; else inverse keyed UPDATE with confirm |

### Alternatives considered

| Alternative | Why rejected for this POC |
|-------------|---------------------------|
| Cloud LLM default | User lock: Ollama-only internal demo |
| Postgres-only (no Iceberg) | Loses snapshot audit story central to OTF thesis |
| Full TPC-DS 24 tables in chat UX | Too cryptic; curate business mart instead |
| AdventureWorks / tiny samples | Fails millions-of-rows bar |
| Agent scans Parquet directly | Bypasses engine pruning; forbidden (WB-CAT-02) |
| Spark as default engine | Ops weight for laptop POC |

### Reference Architecture Assumptions

| Assumption from Reference | Source | Valid for POC? | Impact if Invalid | Mitigation |
|---------------------------|--------|----------------|-------------------|------------|
| Tool-using agent + schema validation yields trustworthy SQL | Text-to-SQL / agent patterns | Partial | Hallucinated joins | Live schema validate; FK/glossary; clarify |
| Iceberg commits are atomic | Iceberg spec | Yes | Partial publishes | Audit only after success |
| OpenAI-compatible `/v1` works for Ollama | Ollama API | Yes (verify tags) | Adapter fails | Health check; pin working tags |
| TPC-DS models retail BI well enough | TPC-DS benchmark | Yes for POC | Weak business story | Business names + glossary overlay |
| Hybrid RAG (cold/warm/deepen) reduces context blow-up | Architecture brief | Yes | OOM / noise | Session pack + budgets for local profile |

---

## Detailed Design

### Component summary

| Component | Responsibility | Code anchor | Owns / interfaces | Requirement IDs |
|-----------|----------------|-------------|-------------------|-----------------|
| Chat UI | Session UX, progress, confirm modal, working set | `apps/chat/` | Control API only | WB-UI-01–04, BB-07, BB-20 |
| Control API | Sessions, turns (SSE), confirm, glossary CRUD | `services/control_api/` | Agent, control store | WB-API-01–02, BB-21 |
| Agent runtime | Skills, clarify, tool loop, narration | `services/agent/` | Tools, LLM adapter | WB-AG-01–04, BB-01, BB-24 |
| LLM adapter | Ollama `/v1` chat + embeddings client | `services/agent/llm/` | Ollama host | WB-LLM-01–04 |
| Tool adapters | Bound catalog/SQL/write tools | `services/agent/tools/` | Catalog, policy, execution | WB-AG-02 |
| Semantic / glossary | Hybrid index + owner metrics | `services/semantic/` | Postgres/pgvector | WB-SEM-01–05, BB-04, BB-08–09 |
| Catalog connector | List/describe Iceberg, snapshots, allow-list props | `services/catalog/` | Iceberg/MinIO | WB-CAT-01–02 |
| Policy gate | ACL, DDL ban, LIMIT, write rules, confirm | `services/policy/` | Executor | WB-POL-01–04, BB-03, BB-11 |
| Query executor | EXPLAIN / read / write via DuckDB | `services/execution/` | DuckDB, Iceberg | WB-EX-01–02, BB-10 |
| Control store | Sessions, audit, tokens, prefs | `services/control_store/` | Postgres | WB-CTL-01–04 |
| Warehouse | TPC-DS mart seed + dictionary | `warehouse/` | MinIO/Iceberg | WB-WH-01–02, ADR 0004 |
| Eval harness | Golden SQL + E1–E8 conversations | `eval/` | All | WB-EV-01–03 |

### Contract index (boundary surfaces)

| Operation / event | Authoritative path (repo) | Shape summary (one line) | Deeper detail |
|-------------------|---------------------------|--------------------------|---------------|
| `POST /sessions` | `services/control_api/` | `{tenant_id, user_id}` → `session_id` | LLD |
| `POST /sessions/{id}/turns` | `services/control_api/` | utterance → streamed events | LLD |
| `POST /sessions/{id}/confirm` | `services/control_api/` | `{confirm_token}` → write result/reject | LLD |
| `GET /sessions/{id}/working-set` | `services/control_api/` | tables + assumptions | LLD |
| Glossary CRUD | `services/control_api/` | synonyms, metrics, allow-list (owner) | LLD |
| `list_tables` | `services/agent/tools/` | namespace → table cards | LLD |
| `describe_table` | `services/agent/tools/` | schema, partitions, comments, snapshots | LLD |
| `search_semantics` | `services/agent/tools/` | query → ranked hits | LLD |
| `propose_sql` | `services/agent/tools/` | intent → SQL + bind notes | LLD |
| `explain_sql` | `services/agent/tools/` | SQL → EXPLAIN + prune note | LLD |
| `execute_read` | `services/agent/tools/` | SQL + limits → grid/error | LLD |
| `propose_write` | `services/agent/tools/` | intent → preview + UPDATE/MERGE + token | LLD |
| `execute_write` | `services/control_api/` confirm | **not a model tool** — `POST /v1/sessions/{id}/confirm` | LLD |
| `ask_user` | `services/agent/tools/` | structured questions | LLD |
| `query.executed` | `services/control_store/` | SQL, principal, rowcount, duration | LLD |
| `mutation.committed` | `services/control_store/` | SQL, before/after snapshot_id, keys | LLD |
| `GET /health` | `services/control_api/` | Ollama reachability + model id | LLD |

### Component: Control API + Chat UI

#### APIs and interfaces (boundary / surface)

HTTP session/turn/confirm/working-set as in contract index. Turn stream emits text, clarify, preview, progress, error events (WB-API-02).

### Component: Agent + LLM + tools

#### APIs and interfaces (boundary / surface)

Tool list above. LLM: OpenAI-compatible `POST {LLM_BASE_URL}/chat/completions` with tools; embeddings via `/embeddings`. POC: `LLM_BASE_URL=http://127.0.0.1:11434/v1`.

Skills for POC: **retail merchandising analyst** + **generic analyst** fallback (warehouse_ops/banking skills not primary).

#### Primary workflow — step table (critical happy path: retail read E1)

| Step | Actor | System / component | API or event | Data artifact |
|------|-------|--------------------|--------------|---------------|
| 1 | Analyst | Chat UI | `POST .../turns` | utterance e.g. “categories hurting margin this quarter?” |
| 2 | Agent | Semantic | `search_semantics` | hits for `margin`, fiscal period |
| 3 | Agent | Agent | `ask_user` | fiscal vs calendar; banner scope (synthetic) |
| 4 | Analyst | Chat UI | turn reply | “Fiscal Q3, all banners” |
| 5 | Agent | Tools | `propose_sql` | SELECT … JOIN dim_item, dim_date … |
| 6 | Agent | Policy + Execution | `execute_read` | result grid (LIMIT applied) |
| 7 | Agent | Chat UI | narrate | outcome text; no invented rows |

#### Workflow diagrams

```mermaid
sequenceDiagram
  autonumber
  participant U as Analyst
  participant UI as Chat UI
  participant API as Control API
  participant AG as Agent
  participant SEM as Semantic
  participant POL as Policy
  participant EX as DuckDB
  participant OL as Ollama

  U->>UI: ask margin by category
  UI->>API: POST /turns
  API->>AG: run turn
  AG->>OL: complete(+tools)
  AG->>SEM: search_semantics
  AG->>UI: ask_user (fiscal vs calendar)
  U->>UI: Fiscal Q3
  UI->>API: POST /turns
  API->>AG: continue
  AG->>AG: propose_sql (schema validate)
  AG->>POL: execute_read
  POL->>EX: SELECT ... LIMIT
  EX-->>POL: rows
  POL-->>AG: grid
  AG->>UI: narrate
```

### Component: Policy + Execution + Catalog

#### APIs and interfaces (boundary / surface)

Catalog describe/list; executor read/write/explain; policy rejects DDL, unbounded UPDATE, off-allow-list writes, missing confirm.

POC write allow-list (enterprise): **`dim_promotion.status`** (`draft`→`approved` only), **`dim_promotion.owner`**. Personal-table allow-lists from architecture §9 are demoted with those scenarios.

#### Primary workflow — step table (critical happy path: confirm-gated write E8)

| Step | Actor | System / component | API or event | Data artifact |
|------|-------|--------------------|--------------|---------------|
| 1 | Steward | Chat UI | turn | “Approve Winter Clearance promo” |
| 2 | Agent | Tools | `propose_write` | preview SELECT + UPDATE + `confirm_token` |
| 3 | Steward | Chat UI | confirm modal | table, row count, SQL |
| 4 | Steward | Control API | `POST .../confirm` | `{confirm_token}` |
| 5 | Policy | Execution | `execute_write` | keyed UPDATE; Iceberg commit |
| 6 | Control store | Audit | `mutation.committed` | before/after snapshot_id (synthetic ids) |

#### Workflow diagrams

```mermaid
sequenceDiagram
  autonumber
  participant U as Steward
  participant UI as Chat UI
  participant API as Control API
  participant AG as Agent
  participant POL as Policy
  participant EX as DuckDB
  participant AUD as Control store

  U->>UI: approve promo
  UI->>API: POST /turns
  API->>AG: run
  AG->>AG: propose_write + preview SELECT
  AG->>UI: confirm modal
  U->>UI: confirm
  UI->>API: POST /confirm
  API->>POL: execute_write(token)
  POL->>EX: UPDATE dim_promotion WHERE promo_id=...
  EX-->>POL: ok + snapshots
  POL->>AUD: mutation.committed
  POL-->>UI: success summary
```

### Component: Semantic / glossary

Cold catalog cards always available; warm pack = tables in play + one-hop joins; deepen only on ambiguity/SQL failure. Metric formulas from glossary rows only (WB-SEM-02).

### Component: Warehouse + Eval

TPC-DS generate → business-named Iceberg tables → column dictionary → glossary seed → golden SQL for E1–E8. CI: seed + golden SQL without LLM; conversation: mock then `eval-local` (Ollama).

### Recovery and Restore Operations

#### Restore scope and triggers

| Trigger | State restored |
|---------|----------------|
| User undo after agent write | Last mutation on named table via audit `before_snapshot_id` |
| Catalog schema drift | Warm semantic pack invalidation + rebuild |
| Control DB restore | Sessions, glossary, audit from Postgres backup; re-embed |
| Failed write | No partial Iceberg publish; no audit row |
| Demo reset | Recreate mart from `warehouse/seed/` / TPC-DS generator |

#### Restore APIs and interfaces (boundary / surface)

- `POST /sessions/{id}/turns` (undo intent) → `propose_write` / dedicated restore tool (LLD names) → confirm → rollback or inverse UPDATE  
- Catalog version listener → invalidate session pack  
- Ops: Postgres restore runbook; `make seed` reset  

#### Recovery workflow — step table (critical recovery path)

| Step | Actor | System / component | API or event | Data artifact |
|------|-------|--------------------|--------------|---------------|
| 1 | User | Chat UI | turn | “Undo that promo approval” |
| 2 | Agent | Control store | read audit | last `mutation.committed` + `before_snapshot_id` |
| 3 | Agent | Tools | propose restore | preview + confirm_token |
| 4 | User | Control API | confirm | token |
| 5 | Execution | Iceberg | rollback / inverse UPDATE | table at prior snapshot |
| 6 | Audit | Control store | mutation.committed | new snapshot pair |

#### Recovery workflow diagrams

```mermaid
sequenceDiagram
  autonumber
  participant U as User
  participant AG as Agent
  participant AUD as Audit
  participant EX as DuckDB/Iceberg

  U->>AG: undo last write
  AG->>AUD: load before_snapshot_id
  AG->>U: confirm restore
  U->>AG: confirm
  AG->>EX: rollback to before_snapshot_id
  EX-->>AG: new snapshot
  AG->>AUD: record restore mutation
```

#### Recovery design decisions

| Decision | Options | Chosen | Recovery-Specific Consequences |
|----------|---------|--------|--------------------------------|
| Undo mechanism | Inverse SQL only vs Iceberg rollback | **Prefer snapshot rollback**; inverse UPDATE fallback | Needs snapshot ids on every write |
| Vector restore | Backup vectors vs rebuild | **Rebuild from glossary+catalog** | Vectors never SoT |
| Demo reset | Manual DELETE vs reseeding | **`make seed` regenerate** | Idempotent SF1 load |

### Key design decisions (component level)

| Decision | Options | Chosen | Consequences |
|----------|---------|--------|--------------|
| LLM process placement | Ollama in Compose vs host | **Host Ollama** | GPU/Metal; `host.docker.internal` |
| Skill set for POC | Full S1–S7 skills vs retail-focused | **Retail + generic** | Less router noise |
| Write allow-list POC | Many tables vs promo only | **`dim_promotion` primarily** | Matches E8 |
| Dual SQL dialect | DuckDB + Postgres primary | **DuckDB primary**; Postgres optional mirror | Avoid dialect debt |

### Alternatives considered (component level)

- Bundling model weights in Compose — rejected (size, GPU).  
- UI talking to Ollama — rejected (WB-UI-01).  
- Soft-delete for promo — rejected (hard status transition).

---

## Test strategy

### Scope

- **Unit / component:** policy predicates, confirm-token reuse, schema validation, glossary search, sanitization.
- **Contract:** Control API + tool shapes (snapshots in LLD); catalog vs column dictionary.
- **End-to-end / acceptance:** E1–E8 golden SQL on live DuckDB; mock-LLM conversation paths; optional `eval-local` with Ollama.

### Environments and data

- Local Compose: Postgres, MinIO, API, UI; Ollama on host.  
- Warehouse: TPC-DS **SF1** in CI; SF10 optional on demo machine.  
- Synthetic identifiers only.

### Critical scenarios (including negatives)

- Unbounded UPDATE rejected; write without confirm rejected; off-allow-list rejected.  
- Semi-additive inventory: never SUM across days (E5 anti-pattern).  
- Fiscal vs calendar clarification before E1.  
- Ollama down → `/health` fail / degraded mode (no silent cloud).  
- Catalog version bump invalidates warm pack.

### Trace to LLD

Detailed cases, mocks, automation → **`generated-docs/lld/otf-agentic-sql/LLD.md`**.

---

## Dependencies and Consumer Impact

### Dependent Components

| Dependent component | Impact assessment | Description |
|---------------------|-------------------|-------------|
| Chat UI | Large | New app |
| Control API / Agent | Large | Greenfield |
| Ollama host | Medium | Required runtime dependency |
| TPC-DS tooling | Medium | Seed pipeline |
| Future SaaS engine swap | Small now | Interface seams only |

### Shared State Consumers

| Consumer | Read Pattern | Impact of Change | Validation Required |
|----------|--------------|------------------|---------------------|
| Chat UI | Session + working set | Schema of events | Contract tests |
| Agent runtime | Glossary, catalog, audit | Tool contracts | Eval E1–E8 |
| Policy gate | Allow-list, tokens | Write safety | Golden deny tests |
| Semantic index | Catalog version, glossary | Stale packs | Invalidation test |
| Query executor | Iceberg tables | Mart DDL change | Golden SQL |
| Eval harness | All of above | Fingerprints | CI seed + golden |
| Future tenant provisioner | `tenant_id` rows | Isolation later | Schema review |

### Consumer Validation Plan

- **Policy / executor:** CI deny+allow suite on every mart change.  
- **Semantic:** rebuild + search smoke after glossary/catalog change.  
- **Eval:** re-run golden SQL fingerprints after seed scale change.  
- **UI:** manual confirm modal against E8 once API stable.

---

## Intellectual property

### Inventions

1. *(TBD — assess whether hybrid RAG + confirm-gated Iceberg write protocol is novel enough for IDF)*  
2. —  
3. —

Were Invention Disclosure Forms (IDFs) submitted for the inventions listed? [ ] Yes [x] No  

If No, submit an IDF for each invention per local policy if counsel advises.

---

## Third Party Technology (TPT)

### New TPT

| New TPT | Where / how used |
|---------|------------------|
| DuckDB | Query execution over Iceberg |
| Apache Iceberg / pyiceberg | Table format + catalog ops |
| MinIO | S3-compatible object store |
| PostgreSQL + pgvector | Control plane + embeddings |
| Ollama | Local LLM + embeddings runtime |
| Qwen coder weights (via Ollama) | Chat / tool calling |
| nomic-embed-text | Embeddings |
| TPC-DS generator / tools | Synthetic retail warehouse (benchmark license — no certification claim) |
| FastAPI / Python 3.12 | API and services |

Follow org OSS / TPT onboarding policy before any production use. This POC is internal-only.

---

## Checklist

### Performance

1. Request QPS and 95th percentile latency expectations. → **Not an SLO** for POC; UX shows progress. Interactive latency dominated by **Ollama** generation, not DuckDB on SF1 demo queries with predicates.

### Scale

1. Horizontal scaling — **no** for POC (single box). SaaS later may scale API/engine separately.  
2. Vertical scaling — more RAM/VRAM for larger Ollama tags and SF10.  
3. Bottlenecks — DuckDB single-node; Ollama VRAM; one-box CPU contention (embed + generate + scan).

### Security

1. Credentials — Compose secrets / env names only; Ollama needs no API key; no secrets in git.  
2. Firewall / ports — localhost UI/API; Ollama `11434`; MinIO/Postgres on Compose network.  
3. RBAC — user principal on execute; owner identity for glossary/writes.  
4. Certificates — local HTTP for POC; TLS if exposed later (out of scope).  
5. Customer data — **synthetic TPC-DS only**; sanitize prompt inputs from comments/glossary.

### Resiliency

1. Failure modes — Ollama down, MinIO down, Postgres down, DuckDB OOM, bad tool JSON.  
2. Degradation — health check; degraded mode without LLM; policy still blocks unsafe SQL.

### Multi-tenancy

1. Isolation — `tenant_id` on control rows; single demo tenant now.  
2. Performance predictability — single user assumed.  
3. Migration — later attach `tenant_id` + RLS; not built.

### Upgrade

1. Backward compatibility — greenfield; freeze tool/API shapes in LLD.  
2. Dependent upgrade order — seed before agent eval; Ollama model pin documented.  
3. Blast radius — local machine only.

### Flags and controlled rollout

1. Persistent state — feature flags not required for single-user POC; seed reset is the control.  
2. Controlled rollout — N/A (internal).

### Cost implications

1. Cloud cost — **N/A** (local).  
2. Customer-visible cloud workload — none.  
3. Sizing — disk for SF1 (~1 GB) / SF10 (~10 GB); RAM for DuckDB + chosen Ollama model.

---

## Deployment

**Topology (mode A — POC):** single developer/manager machine.

| Process | Role |
|---------|------|
| `ui` | Chat frontend |
| `api` | Control API + agent (DuckDB in-process or sidecar) |
| `postgres` | Control DB + pgvector |
| `minio` | Iceberg data/metadata |
| `ollama` | **Host** process (not in MinIO network); API reaches via `host.docker.internal` / extra_hosts |

Config by **name** only: `LLM_PROVIDER`, `LLM_BASE_URL`, `LLM_MODEL`, `EMBEDDING_MODEL`, warehouse URI, Postgres DSN name, MinIO endpoint name — values via local env (`<REDACTED>`).

SaaS (mode D) is a future topology swap of engine/IAM/object store — same agent interfaces.

---

## Observability

1. **Goals / categories:** turn stage latency (plan / semantics / LLM / execute / narrate); SQL success vs clarify rate; write reject reasons (policy); Ollama health; catalog invalidations; golden eval pass rate.  
2. **Alert intent:** fail `/health` if Ollama unreachable when provider is `ollama`; surface seed/eval failures in CI. Concrete metric names and queries → **LLD** (DS-012).

---

*End of HLD — `otf-agentic-sql`. Next: review/approve, then LLD at `generated-docs/lld/otf-agentic-sql/LLD.md`.*
