# Architecture — Personal Lake Assistant (v1)

**Status:** Active POC design (manager-aligned 2026-09-03); supersedes personal-lake-first narrative for implementation  
**Feature slug:** `otf-agentic-sql`  
**Date:** 2026-08-19 · **Updated:** 2026-09-03  
**Audience:** HLD/LLD authors, implementers  
**Product freeze (archive):** [README.md](README.md) · [ADR 0001](decisions/0001-product-direction.md) · [ADR 0002](decisions/0002-freeze-v1.md)  
**POC eval suite:** [scenarios/enterprise-retail-e1-e8.md](scenarios/enterprise-retail-e1-e8.md) (E1–E8) · archive S1–S7 in [scenarios/README.md](scenarios/README.md)  
**Requirements:** [sdlc-context/plans/otf-agentic-sql/requirements-scorecard.md](sdlc-context/plans/otf-agentic-sql/requirements-scorecard.md)  
**Implementation plan:** [sdlc-context/plans/otf-agentic-sql/plan.md](sdlc-context/plans/otf-agentic-sql/plan.md)  
**Engineering defaults:** [decisions/0003-v1-engineering-defaults.md](decisions/0003-v1-engineering-defaults.md) (**Accepted**)  
**Enterprise data:** [decisions/0004-enterprise-data-poc.md](decisions/0004-enterprise-data-poc.md) (**Accepted**)

This document is the **component-level architectural brief**. It is intentionally *not* an HLD: no approvals block, no full checklist, no Mermaid sequences (those belong in HLD Detailed Design). `/sdlc-generate-hld` should consume this plus the scorecard and plan.

---

## 1. System context

**In scope (v1 personal lake):** one user, `tenant_id = personal`, Iceberg tables on a local object store, a chat UI, an agent loop (clarify → SQL → execute → narrate; optional confirm-gated write), owner-curated glossary, hybrid semantic index, Postgres control plane, DuckDB as the query engine.

**Actors**

| Actor | Role |
|-------|------|
| End user | Asks outcomes; confirms writes; sees working set, progress, and narrated results |
| Data owner | Same person in personal v1; publishes glossary, write allow-list, metric definitions |
| Agent runtime | Selects skill, calls tools, never invents columns or metric formulas |
| Query engine | Truth, pruning, Iceberg commits |
| Orchestrator (S7 only) | External; agent only sets `backfill_requested` — does not run pipelines |

**Out of scope (v1):** Delta/Hudi, multi-tenant isolation enforcement, interactive engines (Trino/StarRocks), running pipelines, free-form DDL, wholesale row data in RAG, hard latency SLOs.

```mermaid
flowchart TB
  subgraph actors["Actors"]
    U[End user / data owner]
  end
  subgraph system["System boundary — Personal Lake Assistant"]
    UI[Conversation UI]
    API[Control API]
    AG[Agent runtime]
    SEM[Semantic / RAG]
    CAT[Catalog connector]
    POL[Policy gate]
    ENG[Query engine DuckDB]
    CDB[(Control DB Postgres)]
    OBJ[(Object store MinIO)]
    ICE[Iceberg metadata + data files]
  end
  LLM[LLM provider — config name only]
  ORCH[External orchestrator — S7]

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
  AG -.-> LLM
  POL -.-> ORCH
```

---

## 2. Four planes → components

Align names with the [README four-plane sketch](README.md). **Code anchors** are the *target* tree (greenfield; no packages exist yet). HLD Component summary must reuse these names.

| Plane | Component | Responsibility | Code anchor |
|-------|-----------|----------------|-------------|
| Conversation | Chat UI | Session, messages, working-set panel, write-confirm modal, progress stages | `apps/chat/` |
| Conversation | Control API | HTTP boundary for sessions, chat turns, confirm tokens, glossary owner ops | `services/control_api/` |
| Agent | Agent runtime | Skill select, clarify loop, tool orchestration, narration | `services/agent/` |
| Agent | Tool adapters | Bound implementations of catalog/semantic/SQL/write tools | `services/agent/tools/` |
| Semantic | Semantic index | Hybrid: cold catalog cards, warm session graph, on-demand deepen | `services/semantic/` |
| Semantic | Glossary service | Owner-published synonyms, metrics, join hints; never invented in chat | `services/semantic/glossary/` |
| Execution | Catalog connector | List/describe Iceberg tables, properties, snapshots, allow-list props | `services/catalog/` |
| Execution | Policy gate | ACL as user principal, forbidden DDL, cost/LIMIT, write allow-list + keyed predicate + confirm token | `services/policy/` |
| Execution | Query executor | `EXPLAIN` / read / write via DuckDB; Iceberg snapshot ids on mutations | `services/execution/` |
| Control | Control DB access | Sessions, audit, prefs, confirm tokens, RAG collections, `tenant_id` | `services/control_store/` |
| Data | Demo warehouse | TPC-DS retail mart + glossary seed | `warehouse/` |
| Eval | Scenario harness | Golden conversations E1–E8 | `eval/` |

**Invariant:** RAG is for *semantics and discovery*. DuckDB + Iceberg is for *truth, pruning, and commits*. Do not index wholesale row data.

**Tenancy seam:** every control-plane row and catalog namespace is keyed by `tenant_id` (v1 value `personal`). Business logic must not special-case “single user.”

---

## 3. Data stores

| Store | Holds | Consumers |
|-------|--------|-----------|
| MinIO (S3 API) | Iceberg data files + metadata JSON / manifests | Catalog connector, DuckDB |
| Iceberg catalog (REST or Hadoop/warehouse root) | Namespaces, table pointers, snapshot history | Catalog connector, executor |
| Postgres | Sessions, messages, audit (SQL + snapshot ids), glossary, write allow-list, confirm tokens, user prefs | Control API, agent, policy, semantic |
| pgvector (same Postgres) | Embeddings for catalog cards + glossary + playbooks | Semantic index |
| Session working set (control DB + in-memory) | Tables in play + one-hop join neighbors | Agent, UI |

Shared-state consumers (for HLD **Dependencies and Consumer Impact**): Chat UI, Agent runtime, Policy gate, Semantic index, Query executor, Eval harness, future SaaS tenant provisioner. A catalog version bump must invalidate session RAG for **all** of these, not only the chat path.

---

## 4. Data movement (narrative)

User message enters Chat UI → Control API appends it to the session → Agent runtime loads session working set, owner glossary, and skill tags → optional `search_semantics` / `describe_table` → optional `ask_user` → `propose_sql` validated against live schema → optional `explain_sql` → Policy gate → `execute_read` on DuckDB (LIMIT, timeout) → Iceberg pruning via table metadata → results narrated; working set updated.

On mutation intent: Agent proposes a diff → preview `SELECT` of affected rows → UI confirm → `execute_write` only with valid confirm token, allow-listed table/columns, UPDATE/MERGE, keyed predicate → Iceberg commit → audit stores before/after snapshot ids.

S6 undo: user-triggered recovery uses Iceberg time travel / rollback of the assistant’s last commit on that table (see §7), not a silent inverse guess.

---

## 5. UI architecture (v1)

Not a micro-frontend. Single **local chat app** talking to Control API.

| Surface | Behavior |
|---------|----------|
| Thread | User/assistant messages; structured clarification widgets (`ask_user`) |
| Working set | Visible tables + assumptions (grain, fiscal vs calendar, timezone) |
| Progress | Stages: planning / retrieving semantics / explaining / scanning / narrating (latency is not an SLO; UX must still show work) |
| Write confirm | Natural-language diff + SQL + row count + table name; explicit confirm required |
| Owner glossary | Separate owner workflow (forms or markdown import) — not casual chat mutations |

Backend vs UI: SQL generation, policy, and execution stay on the server. UI never talks to DuckDB or MinIO directly.

UX mocks: **none**. Use [enterprise-retail-e1-e8.md](scenarios/enterprise-retail-e1-e8.md) as the UX contract.

---

## 6. Boundary contract index (HLD input)

Authoritative implementations will live under `services/agent/tools/` and `services/control_api/`. Shapes are one-line; full schemas → LLD.

| Operation / event | Target path | Shape summary |
|-------------------|-------------|---------------|
| `POST /sessions` | `services/control_api/` | Create session `{tenant_id, user_id}` → `session_id` |
| `POST /sessions/{id}/turns` | `services/control_api/` | User utterance → streamed assistant events |
| `POST /sessions/{id}/confirm` | `services/control_api/` | `{confirm_token}` → write result or reject |
| `GET /sessions/{id}/working-set` | `services/control_api/` | Tables + assumptions |
| Owner glossary CRUD | `services/control_api/` | Synonyms, metrics, allow-list (owner identity) |
| Tool `list_tables` | `services/agent/tools/` | Namespace → table cards (name, owner, tags) |
| Tool `describe_table` | `services/agent/tools/` | Schema, partitions, comments, snapshots |
| Tool `search_semantics` | `services/agent/tools/` | Query → ranked glossary/schema hits |
| Tool `propose_sql` | `services/agent/tools/` | Intent + working set → SQL + bind notes |
| Tool `explain_sql` | `services/agent/tools/` | SQL → engine EXPLAIN + partition pruning note |
| Tool `execute_read` | `services/agent/tools/` | SQL + timeout/max_rows → result grid or error |
| Tool `propose_write` | `services/agent/tools/` | Intent → preview SELECT + UPDATE/MERGE + confirm_token |
| Tool `execute_write` | `services/agent/tools/` | confirm_token → rowcount + snapshot ids |
| Tool `ask_user` | `services/agent/tools/` | Structured questions (enum/date/table pick) |
| Audit event `query.executed` | `services/control_store/` | SQL, principal, rowcount, duration |
| Audit event `mutation.committed` | `services/control_store/` | SQL, before/after snapshot_id, keys |

Policy (not a user-facing API): reject DDL, unbounded writes, writes off allow-list, missing confirm, `blocking` DQ waiver unless owner (S7).

---

## 7. Recovery and restore (HLD-mandatory persistence)

| Trigger | What is restored | How |
|---------|------------------|-----|
| User “undo that” (S6) | Last assistant Iceberg commit on named table | Confirm → rollback to `before_snapshot_id` recorded in audit, or inverse keyed UPDATE if rollback unsupported |
| Catalog schema drift | Session semantic pack | Invalidate warm index on catalog version change; rebuild from catalog + glossary |
| Control DB loss | Sessions, glossary, audit | Postgres backup/restore; RAG embeddings rebuilt from glossary + catalog (source of truth is not the vector table) |
| Failed write mid-commit | Table data | Iceberg atomic commit: no partial file publish; audit only on success |
| Eval / demo reset | Warehouse | Recreate Iceberg tables from `warehouse/seed/` |

HLD must give this section equal rigor to the read/write happy paths (step table + sequence).

---

## 8. Agent skills vs router

Skills are **playbooks + table tags**, not separate services. Router inputs: owner tags on tables in the working set + classified intent (`lookup` \| `planner` \| `updater` \| `warehouse_analyst` \| `ops`).

Skills required for POC: **retail merchandising analyst** + **generic analyst** fallback. Archive skills (subscription, leave, banking, travel, warehouse ops) are not POC acceptance.

---

## 9. Demo write allow-list (POC)

Canonical owner allow-list for the **enterprise retail** seed warehouse:

| Table | Columns | Notes |
|-------|---------|--------|
| `dim_promotion` | `status` (`draft`→`approved` only), `owner` | E8 |

Personal-table allow-lists (subscriptions, meetings, thermostat, DQ) from the v1.0 archive are **not** in the POC mart.

Mutation style: **hard `UPDATE`/`MERGE`**.

---

## 10. Trust, identity, LLM

- Execute SQL as the **user principal** (v1: mapped Iceberg/DuckDB role `personal`).
- Sanitize catalog comments and glossary text before they enter prompts (prompt-injection surface).
- LLM endpoint is configuration **name** only (`LLM_PROVIDER=ollama`, `LLM_BASE_URL`, `LLM_MODEL`); no secrets in repo for POC.
- **POC LLM:** Ollama only (manager-internal demo). Adapter stays OpenAI-compatible so a cloud URL can be added later without forking. Details: [llm-and-automation.md](sdlc-context/plans/otf-agentic-sql/llm-and-automation.md).
- Default models: `qwen3-coder:30b` (fallback `qwen2.5-coder:7b`); embeddings `nomic-embed-text`.
- **Tracking:** no Jira epic — internal POC.
- Exploratory reads always `LIMIT`; writes always keyed.
- PII in S5: mask account/customer identifiers unless ACL says otherwise (personal demo may use synthetic ids only).

---

## 11. Technology summary (proposed)

| Area | Choice | Rationale |
|------|--------|-----------|
| Language | Python 3.12 | DuckDB, pyiceberg, LLM SDKs |
| Control API | FastAPI | SSE/streaming turns; typed tools |
| Chat UI | Lightweight web (FastAPI + HTMX or similar) | No MFE; ship a confirm modal without a JS SPA tax |
| Table format | Iceberg | Engine-agnostic; snapshot audit |
| Engine | DuckDB | Personal v1; latency not SLO |
| Object store | MinIO | Local, S3 API; SaaS later swaps bucket |
| Catalog | REST catalog or warehouse filesystem catalog via pyiceberg | Start filesystem if REST is extra ops |
| Control DB | Postgres 16 | `tenant_id` + later RLS |
| Vectors | pgvector | Same DB; per-tenant collections later |
| Agent orchestration | Explicit tool loop (LangGraph-class or hand-rolled) | Deterministic tool policy easier to audit than free function-calling |
| LLM adapter | OpenAI-compatible HTTP (`/v1`) | Talks to Ollama; cloud URL optional later |
| Local inference | **Ollama on host (POC required)** | GPU/Metal; not inside MinIO compose |
| Local chat model | Qwen coder tier (see llm-and-automation.md) | SQL + tool_calls |
| Local embeddings | nomic-embed-text | Rebuild index if model changes |
| Eval | pytest + mock LLM (merge) + `eval-local` (Ollama) | E1–E8 / golden SQL as gates |

Rejected for v1: Spark as default engine (ops weight), Trino (SaaS), dumping vectors of fact tables, agent-direct Parquet scans.

---

## 12. Deployment mode — local vs cloud vs hybrid

**Decision (ADR 0003):** v1 is a **local-first system**. Cloud SaaS is an **extension topology**, not the v1 product. Do not design two codebases.

“Local vs cloud” is not one switch. Split the stack:

| Layer | v1 default | Can move independently? |
|-------|------------|-------------------------|
| Chat UI + Control API + Agent | Local process | Yes — later a hosted API |
| Control DB + pgvector | Local Postgres | Yes — later managed Postgres |
| Object store + Iceberg files | Local MinIO | Yes — S3/ADLS/GCS (same S3 API) |
| Query engine | In-process DuckDB | Yes — Trino/StarRocks per tenant |
| LLM | **Ollama (POC default)** | Optional later: remote OpenAI-compatible URL |
| Demo warehouse (S1–S7) | Seeded locally | Enterprise later: attach existing lake |

So even “personal v1” is typically **hybrid**: data plane local, **model** often cloud. Fully air-gapped is optional, not assumed.

```mermaid
flowchart LR
  subgraph local["v1 box — one machine"]
    UI[UI + API + Agent]
    PG[(Postgres)]
    MIN[(MinIO Iceberg)]
    DDB[DuckDB]
    UI --> PG
    UI --> DDB --> MIN
  end
  LLM[LLM — local or remote]
  UI -.-> LLM
```

### Modes and when they apply

| Mode | Who it is for | Data + engine | LLM | Fits scenarios |
|------|----------------|---------------|-----|----------------|
| **A. Laptop Compose** (v1) | Developer, personal lake demo | All local | Remote or local | S1, S2, S4, S6 at demo scale; S3/S5/S7 **tiny synthetic** marts |
| **B. Air-gapped local** | Sensitive laptop, no egress | All local | Must be local model | Same as A; quality depends on local model |
| **C. Hybrid lake** | Personal/small team, real files in cloud bucket | Engine local (DuckDB) or small Spark; **catalog + Parquet already on S3** | Remote | Same skills; I/O bound by WAN to object store |
| **D. Cloud SaaS** (post-v1) | Many tenants | Per-tenant warehouse + IAM; Trino/StarRocks | Shared or BYO key | S3, S5, S7 at warehouse scale; S1-style personal tables as tenant data |

**v1 implements A** (B is A with `LLM_BASE_URL` pointing at localhost). C is a **config** of the catalog/warehouse URI, not new agent logic. D is seams we already named (`tenant_id`, engine swap, RLS) — not built now.

Enterprise *scenarios* (S3 merchandising, S5 banking, S7 warehouse ops) are **workload shapes** in the eval suite. They do **not** mean v1 is deployed in a bank. v1 runs those shapes on **small Iceberg seeds**. Real banking/retail lakes are mode D (or C attached to an existing bucket).

### What to check before picking a mode

| Check | Why it matters |
|-------|----------------|
| Where do Parquet/Iceberg files live? | Local disk vs MinIO vs cloud bucket drives latency and cost |
| May table data leave the machine? | If no → air-gapped LLM + no cloud bucket (mode B) |
| May **prompts/metadata** leave the machine? | Schema/comments still go to a remote LLM in A unless you localise the model |
| Concurrent users | DuckDB-in-process is one-box; SaaS needs a shared engine + isolation |
| Table size / scan bytes | DuckDB + LIMIT is fine for demo; S3/S5 facts at real scale need pruning + a warehouse engine |
| Write frequency | Iceberg commits are OK locally; SaaS needs commit rate, conflicts, catalog HA |
| Identity | v1: one principal. Cloud: IdP, per-tenant roles, query-engine IAM |
| Network | Remote LLM = turn latency. Remote object store + local DuckDB = pull-the-lake-over-WAN |
| Cost | Local: disk + optional LLM API. Cloud: warehouse scan $, LLM tokens, egress |

HLD Deployment section should name Compose services for mode A and state D as “same interfaces, different operators.”

### Bottlenecks by mode

**A — Laptop Compose (v1)**

- **DuckDB is the query ceiling:** single node, memory + local disk. Fine for seed S1–S7; dies on “real” S3/S5 fact tables (billions of rows) without partition predicates and smaller files.
- **LLM round-trip dominates interactive latency** if the model is remote — not DuckDB, for demo data.
- **Postgres + MinIO + API on one box:** CPU contention (embed + LLM tokenize + DuckDB scan together).
- **No multi-user:** second session fights the same DuckDB.
- Mitigation already in product: progress UX, LIMIT, session warm-pack not full-lake RAG, latency not an SLO.

**B — Air-gapped**

- Same as A, plus **local model quality and VRAM**. Weak models hallucinate joins more → more clarifications, more failed SQL.
- Embeddings also local (or skip to lexical search).
- Bottleneck: GPU/CPU for both embed and generate; eval scores may drop vs cloud LLM.

**C — Engine local, lake in the cloud**

- **Object-store RTT and GET rate:** DuckDB reading S3 over WAN is the classic bottleneck (many small Iceberg files × latency).
- Metadata chats (`describe_table`) stay cheap; `execute_read` on unpartitioned facts is expensive.
- Writes: commit + manifest PUT to cloud; confirm path still local.
- Mitigation: partition-friendly SQL (already required in S3/S5), file sizing, maybe a closer engine (not v1).

**D — Multi-tenant cloud SaaS**

- **Noisy neighbor** on a shared Trino/cluster; need per-tenant warehouse or resource groups.
- **Catalog + RLS + IAM** become the correctness bottleneck (wrong tenant’s table is worse than slow SQL).
- **RAG index isolation** per tenant; rebuild cost at onboard.
- **Commit contention** on hot allow-listed tables.
- **Cost:** scans and LLM tokens, not RAM on a laptop.
- S7 “is this mart safe” becomes real only when pipeline metadata is in *their* control mart, not the demo seed.

### What we are not deciding in v1

- Cloud provider (AWS vs Azure vs GCP)
- Whether the LLM is OpenAI vs Azure vs on-prem — **config name only**
- Autoscaling, multi-AZ, warehouse sizing

Those belong in a later SaaS HLD. This HLD should say: **mode A runtime, interfaces that allow C/D without rewriting the agent loop.**

---

## 13. What HLD must still add (this brief does not)

- Approval header, Jira epic (ask at HLD time), traceability table from scorecard IDs
- Decision Challenge rows, Reference Architecture Assumptions (Iceberg, tool-using agents)
- Full HLD checklist (performance, scale, security, resiliency, multi-tenancy, upgrade, flags, cost)
- Deployment topology names (compose: `chat`, `api`, `postgres`, `minio`, `duckdb-sidecar` or in-process); cite §12 mode A vs D
- Observability **goals** (HLD) vs metric names (LLD): turn latency stages, SQL success, write reject reasons, catalog invalidations
- 1–2 Detailed Design sequences: (1) read path S3-style, (2) confirm-gated write S1/S7, plus recovery undo S6

---

## 14. Implementation breakdown (summary)

Detail and checkboxes live in `plan.md`. Phases:

0. Repo skeleton + compose (Postgres, MinIO) + Python package layout  
1. Warehouse seed (S1–S7 tables) + catalog connector  
2. Control DB schema + audit + confirm tokens  
3. Policy gate + DuckDB execute_read / execute_write  
4. Semantic + glossary + hybrid RAG  
5. Agent loop + Control API + Chat UI  
6. Eval harness S1–S7; harden writes and recovery  

HLD is **phase-gate 0**: generate and review HLD before writing production code beyond scaffolding. LLD follows HLD for contracts/DDL.
