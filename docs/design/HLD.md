# High-Level Design — otf-agentic-sql

**Project:** Conversational SQL agent over an Iceberg (Open Table Format) retail mart  
**Status:** Final — describes the system as built (v1.1)  
**Companion documents:** [LLD](LLD.md) (contracts, schemas, algorithms) · [Plan](../plan.md) (phases and results) · [Evaluation](../evaluation.md) · [Scenarios E1–E8](../scenarios/e1-e8.md) · [ADRs](../adr/)

### Revision history

| Date | Summary |
|------|---------|
| 2026-09-03 | First design: four planes, Iceberg + DuckDB, local Ollama, E1–E8 retail scenarios |
| 2026-11-01 | Write path hardened: dry-run pre-image hash, bound confirm tokens, confirmed undo |
| 2026-11-04 | Evaluation and demo readiness: E1–E8 conversations, N1–N8 negatives, live-model matrix |
| 2026-11-08 | Final: live-model context, model A/B, S100 suite, `propose_sql` template fallback; requirements, data strategy and LLM runtime notes merged into this document |

---

## 1. Problem and thesis

Business users ask questions in business words ("which categories are hurting margin this quarter?"). Answering them needs the right tables, the right joins, the owner's metric definitions, the right period and the right grain. A text-to-SQL model on its own guesses all of these and, if it can write, can damage data.

**Thesis:** an agent can turn a stated outcome into grounded SQL results, or one sharp clarifying question, if

1. the model only reaches data through **tools** that run behind a **server-side policy**;
2. metric definitions come from a **data-owner glossary**, not from the model's weights;
3. the warehouse is an **open table format** (Iceberg) whose snapshots make every write auditable and reversible;
4. writes need a **preview, a human confirmation and a single-use token**, so the model can never mutate data on its own.

The project tests this thesis on a TPC-DS-derived retail mart with a local LLM (Ollama) on a CPU-only machine, and measures it with three evaluation suites.

## 2. Goals and non-goals

**Goals**

- Natural-language questions answered from a multi-million-row Iceberg mart with SQL the agent writes, validated against the live schema.
- One high-value clarification (fiscal vs calendar, period, as-of date, which promotion) instead of a guess.
- Read-only by default; one controlled write (promotion approval) with preview, confirm, audit and undo.
- Owner glossary as the source of metric definitions; semi-additive inventory never summed across days.
- Fully local: data, engine, control plane and model on one machine; no cloud credentials.
- Deterministic merge gate (scripted mock model) plus live-model evaluation.

**Non-goals**

- Production deployment, real customer data, multi-user authentication.
- Interactive engines (Trino/StarRocks), Delta/Hudi, REST Iceberg catalog — documented extension seams only.
- Cloud LLMs. The adapter is OpenAI-compatible, so a remote URL is a configuration change, but it is not used or evaluated.
- Latency SLOs. CPU inference takes minutes per turn; the UI shows progress instead.

## 3. Business context

**Company (synthetic):** a multi-banner retailer with 50 stores in two regions (East, West), six merchandise categories, seven brands, store and web channels, and seasonal promotions. Data covers fiscal years 1998–2002 (fiscal year = calendar year); inventory snapshots cover 2001.

| Persona | Typical questions | Scenario |
|---------|-------------------|----------|
| Merchandising analyst | Category margin, brand revenue on markdown | E1, E7 |
| Regional manager | Same-store sales vs last year | E2 |
| Marketing | Promotion lift, new vs returning customers | E3, E6 |
| Store operations | Stores with the highest return rate | E4 |
| Inventory planner | Weeks of supply by region | E5 |
| Data steward | Approve a draft promotion (controlled write), undo it | E8 |

## 4. Requirements

Requirement IDs are stable. **Status** reflects the final implementation: *Met*, *Partial* (with the gap stated) or *Out of scope*.

### 4.1 Blackbox (feature level)

| ID | Requirement | Status |
|----|-------------|--------|
| BB-01 | A natural-language outcome returns grounded SQL results or one high-leverage clarification — not a schema dump | Met |
| BB-02 | Default path is read-only `SELECT` | Met |
| BB-03 | Writes need preview, explicit confirm, owner allow-list and a keyed predicate; no unbounded updates, no DDL | Met |
| BB-04 | The agent uses the data-owner glossary for metrics and grain rules; it does not invent definitions | Met (13 owner terms in the prompt) |
| BB-05 | Control plane carries `tenant_id` on every row; no single-user forks (POC tenant `demo`) | Met |
| BB-06 | Iceberg is the only table format | Met |
| BB-07 | No latency SLO; the UI shows progress stages | Met |
| BB-08 | Retrieval (RAG) holds semantics only — no row data, manifests, secrets or PII samples | Met (sample values limited to low-cardinality, non-name columns) |
| BB-09 | Hybrid session scoping: cold catalog index, warm session set, on-demand deepen | Partial — warm working set boosts search; no one-hop join-graph expansion |
| BB-10 | Every read and every write is audited; writes store Iceberg before/after snapshot ids | Met |
| BB-11 | SQL runs as the user principal; exploratory reads are LIMITed | Partial — single demo principal; LIMIT cap and timeout enforced |
| BB-12 | E1–E8 is the acceptance conversation contract | Met (mock); see §11 for live-model results |
| BB-15 | Retail mart with fiscal calendar, star joins, semi-additive inventory, promotion `draft`→`approved` | Met |
| BB-20 | Visible working set (tables, assumptions) in the UI | Met |
| BB-21 | Glossary edits are an owner workflow, not chat | Met (`PUT /v1/glossary/terms`, owner role) |
| BB-22 | Catalog comments and glossary text are untrusted prompt input (sanitized) | Met (pattern sanitizer; glossary SQL fragments validated) |
| BB-23 | Schema change invalidates the session's semantic context | Met (catalog schema hash) |
| BB-24 | Ambiguous columns or joins → one clarification, no hallucinated joins | Partial — schema qualification rejects invented columns; join correctness depends on the model |
| BB-25 | Trino/StarRocks and Delta/Hudi are documented extension seams | Out of scope (documented, §7) |
| BB-26…BB-33 | E1 margin · E2 same-store YoY · E3 promotion lift · E4 return rate · E5 weeks of supply · E6 new vs returning · E7 markdown brands · E8 confirmed approve + undo | Met with the scripted model; live-model accuracy in §11 |

### 4.2 Whitebox (per component)

| ID | Requirement | Status |
|----|-------------|--------|
| WB-UI-01 | The chat UI never talks to DuckDB, MinIO or the LLM | Met |
| WB-UI-02 | Write confirm shows table, row count, plain-language change and SQL; confirm posts only the token | Met |
| WB-UI-03 | Progress events map to stages | Partial — stages are `plan`, `llm`, `tool` |
| WB-UI-04 | Working-set panel reflects server session state | Met |
| WB-API-01 | Session and turn APIs are tenant-scoped | Met |
| WB-API-02 | Turns stream events (text, clarify, preview, result, error) | Met (SSE) |
| WB-AG-01 | Skill router by owner tags and intent | Not implemented — one generic analyst prompt |
| WB-AG-02 | Tools are the only way to touch catalog, SQL or writes | Met |
| WB-AG-03 | Proposed SQL is validated against the live schema before execution | Met (sqlglot qualify) |
| WB-AG-04 | Narration never invents rows the engine did not return | Partial — results are streamed from the engine; free-text narration is the model's |
| WB-SEM-01 | Index limited to catalog, glossary and playbook text | Met |
| WB-SEM-02 | Metric formulas come from glossary rows | Met |
| WB-SEM-03 | Warm pack includes in-play tables | Met (one-hop neighbours not implemented) |
| WB-SEM-04 | Samples are capped and non-PII | Met (≤ 12 distinct values, name-like columns skipped) |
| WB-SEM-05 | Index is rebuildable from catalog + glossary | Met (`make embed`) |
| WB-CAT-01 | Catalog lists tables, schema, properties, snapshots | Met |
| WB-CAT-02 | The agent never invents file paths or scans raw Parquet | Met |
| WB-EX-01 | DuckDB over Iceberg; EXPLAIN available | Met |
| WB-EX-02 | Reads: timeout + max rows; writes: UPDATE only | Met |
| WB-POL-01 | Allow-list, token, keyed predicate and statement type enforced server-side | Met (sqlglot AST) |
| WB-POL-02 | Promotion status transition `draft` → `approved` only | Met |
| WB-POL-04 | No DROP/DELETE, no unbounded UPDATE; writes only on allow-listed promotion columns | Met |
| WB-CTL-01 | `tenant_id` on all control tables (POC value `demo`) | Met |
| WB-CTL-02 | Audit records principal, SQL, time, row count; writes add snapshot ids and row keys | Met |
| WB-CTL-03 | Confirm tokens single-use, bound to session, tenant, purpose, preview hash and expiry | Met |
| WB-CTL-04 | Postgres is the backup source for sessions, glossary and audit — not for table data | Met |
| WB-WH-01 | Seed matches the mart contract and E1–E8 (synthetic identifiers only) | Met |
| WB-WH-02 | Glossary seed covers margin, net sales, same-store, weeks of supply, fiscal period, markdown | Met (plus 7 more terms) |
| WB-EV-01 | Harness scores clarification, SQL validity, glossary use, policy and write protocol | Met |
| WB-EV-02 | Merge gate is mock + deterministic; live eval is optional | Met |
| WB-EV-03 | Changing the embedding model rebuilds the index | Met |
| WB-LLM-01 | One adapter; Ollama in the POC | Met |
| WB-LLM-02 | Policy runs in-process regardless of provider | Met |
| WB-LLM-03 | Health check for the configured provider | Met (`/v1/health`, `make doctor`) |
| WB-LLM-04 | Audit records provider and model per read | Met |

## 5. Architecture

### 5.1 Four planes

| Plane | Responsibility | Components |
|-------|----------------|------------|
| **Conversation** | Chat, progress, working set, confirm dialog | Chat page (`apps/chat/`), Control API (`services/control_api/`) |
| **Agent** | Tool loop, prompt context, clarification, SQL proposal | `services/agent/` (loop, tool registry, LLM adapter, mock script) |
| **Semantics** | Owner glossary, catalog cards, sample values, vector search | `services/semantic/`, glossary in Postgres, pgvector |
| **Execution** | Policy, engine, catalog, snapshots, audit | `services/policy/`, `services/execution/`, `services/catalog/`, `services/control_store/` |

```mermaid
flowchart TB
  subgraph conv["Conversation plane"]
    UI["Chat UI (browser)"]
    API["Control API (FastAPI, SSE)"]
  end
  subgraph agent["Agent plane"]
    LOOP["Tool loop"]
    TOOLS["Tool registry"]
    LLM["LLM adapter (OpenAI-compatible)"]
  end
  subgraph sem["Semantics plane"]
    GLOS["Owner glossary"]
    IDX["pgvector index"]
  end
  subgraph exec["Execution plane"]
    POL["SQL + write policy (sqlglot)"]
    DDB["DuckDB (in-process)"]
    CAT["pyiceberg catalog"]
  end
  OLL["Ollama (host)"]
  PG[("Postgres 16 + pgvector: sessions, audit, tokens, glossary")]
  MINIO[("MinIO: Iceberg tables (Parquet)")]

  UI -->|REST + SSE| API --> LOOP
  LOOP --> LLM --> OLL
  LOOP --> TOOLS
  TOOLS --> IDX
  TOOLS --> GLOS
  TOOLS --> POL --> DDB --> MINIO
  TOOLS --> CAT --> MINIO
  API -->|confirm / restore| POL
  API --> PG
  GLOS --- PG
  IDX --- PG
```

### 5.2 Data stores

| Store | Holds | Source of truth? |
|-------|-------|------------------|
| MinIO + Iceberg (`mart` namespace) | Facts and dimensions as Parquet with Iceberg metadata and snapshots | Yes, for business data |
| Postgres `otf_control` | Sessions, messages, audit log, confirm tokens, glossary, write allow-list, semantic chunks (pgvector) | Yes, for control state |
| SQLite pyiceberg catalog (`warehouse/.catalog/`) | Iceberg catalog pointers | Rebuilt by `make seed` |
| pgvector `semantic_chunks` | Embeddings of catalog and glossary text | No — derived, rebuilt by `make embed` |

### 5.3 Technology summary

| Concern | Choice | Why |
|---------|--------|-----|
| Table format | Apache Iceberg (pyiceberg) | Open format; snapshots give audit and undo |
| Object store | MinIO (S3 API) | Local, same API as cloud object stores |
| Engine | DuckDB in-process | Fast on SF1-scale on one machine; no cluster |
| SQL analysis | sqlglot (DuckDB dialect) | AST-level policy, qualification and canonical SQL |
| Control plane | Postgres 16 + pgvector | Transactions for tokens/audit and vectors in one service |
| API / UI | FastAPI + SSE, one Jinja2 page with plain JavaScript | Streaming turns; no front-end build |
| LLM runtime | Ollama, OpenAI-compatible `/v1` | Local, no cloud keys; one HTTP client |
| Chat models | `qwen3-coder:30b` (default), `gpt-oss:20b` (alternative) | Mixture-of-experts models are fast enough on CPU |
| Embeddings | `nomic-embed-text` (768-d) | Local, small |
| Agent loop | Hand-rolled tool loop | Small, testable; no framework dependency |

## 6. Key design decisions

| Decision | Choice | Rejected alternative | Reason |
|----------|--------|---------------------|--------|
| Write authority | Model has no write tool; only `POST /confirm` with a single-use token commits | Model calls `execute_write` after asking | A prompt cannot bypass code that does not exist |
| Policy location | Server-side sqlglot AST checks, fail closed | Prompt rules or regexes | Regexes were bypassed in review (`promo_id = 17 OR …`, `SUM` via CTE alias) |
| Preview binding | Token bound to session, tenant, purpose and `sha256(SQL + pre-image)`; re-checked at commit | Token bound to SQL text only | Detects rows changed between preview and confirm (`STALE_PREVIEW`) |
| Undo | Snapshot rollback when the table has not moved since the write, else inverse keyed UPDATE | Always roll back the table | Rollback would erase later writes |
| Semi-additive guard | Deny any `SUM(on_hand_qty)` after resolving CTEs/aliases | Warn only | Wrong inventory totals look plausible; refusal is safer |
| Metric definitions | Whole owner glossary in the system prompt (top retrieved terms above 30) | Rely on `search_semantics` | Live models skipped the search tool and invented formulas |
| SQL generation | Model writes SQL; a slot-filling template covers one-quarter margin/sales; everything else is handed back to the model | Template first with clarify on any gap | Template clarifies ended 22 of 100 turns for qwen (§11) |
| Catalog | pyiceberg SQL catalog (SQLite) over MinIO | REST catalog | One process, one writer; REST is an extension |
| Workers | One API worker; process lock serializes Iceberg commits | Multiple workers | DuckDB in-process and single-writer Iceberg commits |
| Merge gate | Scripted `MockLlm` + deterministic tests; live model optional | Live model in CI | CPU inference takes hours; mocks prove plumbing and policy |

ADRs: [0001 product direction](../adr/0001-product-direction.md) · [0002 design baseline](../adr/0002-freeze-v1.md) · [0003 engineering defaults](../adr/0003-v1-engineering-defaults.md) · [0004 retail TPC-DS data](../adr/0004-enterprise-data-poc.md).

## 7. Deployment

| Mode | Who | Data + engine | LLM | Status |
|------|-----|---------------|-----|--------|
| **A. Single machine** | Developer, demo | Compose (Postgres, MinIO) + API and DuckDB on the host | Ollama on the host | **Implemented** |
| **B. Air-gapped** | Sensitive host, no egress | As A | Local model only | Implemented (A is already fully local) |
| **C. Hybrid lake** | Small team with an existing bucket | DuckDB local; catalog and Parquet on S3 | Local or remote | Configuration of the warehouse URI; not tested |
| **D. Multi-tenant service** | Many tenants | Per-tenant engine (Trino/StarRocks), IdP, row-level security | Shared or per tenant | Extension seam: `tenant_id`, engine and catalog interfaces |

Mode A topology: `deploy/compose.yaml` runs Postgres 16 + pgvector and MinIO (ports bound to `127.0.0.1`) plus a one-shot bucket initializer. Ollama runs on the host (CPU or GPU). The API runs on the host with `UVICORN_WORKERS=1` and binds to `127.0.0.1` unless `API_HOST` is set.

## 8. Data design

### 8.1 Why TPC-DS

| Requirement | How the data meets it |
|-------------|-----------------------|
| Enterprise-shaped domain | Retail decision support: sales, returns, inventory, promotions, customers, stores |
| Precise tables and descriptions | Curated business-named mart + [column dictionary](../data/column-dictionary.md) |
| Millions of rows | SF1-scale: ~2.9M sales lines, ~288k returns, 2M inventory snapshots (~5.3M rows) |
| Reproducible, no PII, no licensing risk | Synthetic generator; TPC-DS shape; no real customers |
| Scenarios with expected SQL | E1–E8 golden SQL with per-scale result fingerprints |

Alternatives considered: AdventureWorks/Northwind (too small), public retail CSVs (weak keys, PII risk), custom Faker data (weaker credibility), banking simulators (different domain).

### 8.2 Mart

Namespace `mart`; business names instead of TPC-DS names (`ss_sold_date_sk` → `sale_date`).

| Table | Grain | Notes |
|-------|-------|-------|
| `fact_store_sales` | sold line | `net_paid`, `cost`, `quantity`, `ext_sales`, `channel` (store/web); `promo_id = 0` = no promotion; `customer_id = -1` = anonymous |
| `fact_store_returns` | return line | `return_amt`, `return_qty` |
| `fact_inventory` | item × warehouse × day | **Semi-additive** — never summed across days |
| `dim_date` | day | fiscal year/quarter/week (fiscal year = calendar year) |
| `dim_store` | store | 50 stores, East/West; stores 10/20/30/40/50 opened 2001-06-01 |
| `dim_item` | SKU | 6 categories, 7 brands, class |
| `dim_customer` | customer | segment |
| `dim_promotion` | promotion | `status`, `owner` (write allow-list), `mechanic` (e.g. markdown) |
| `dim_warehouse` | warehouse | region |

Two seed scales: **TINY** (~800 rows, CI) and **SF1-scale** (~5.3M rows, demos and live evaluation). The SF1 generator hashes each key independently so dimensions are not correlated, and plants the structure the scenarios need (Books at 1.35× cost, mid-2001 store openings, a December 2001 cohort of new customers, ~10% of lines without a promotion). `make seed-sf1` uses TPC-DS `dsdgen` through the DuckDB extension when available.

### 8.3 Owner glossary

13 terms, owner-authored in `warehouse/seed_data/glossary.json`, loaded into Postgres and embedded: margin, sales/revenue (`SUM(net_paid)`), net sales, same-store, promotion lift, no-promotion baseline, return rate, trailing window, weeks of supply, new customer, anonymous customer, fiscal period, markdown. A term may carry an `sql_fragment`; fragments must be a single unqualified scalar expression (validated on write and on use).

### 8.4 Write allow-list

`dim_promotion.status` (`draft` → `approved` only) and `dim_promotion.owner`. One promotion per write, keyed by `promo_id`.

## 9. Main flows

### 9.1 Read (E1)

```mermaid
sequenceDiagram
  autonumber
  participant U as User (chat)
  participant A as Control API
  participant L as Agent loop
  participant M as LLM (Ollama)
  participant T as Tools + policy
  participant D as DuckDB / Iceberg
  U->>A: POST /turns "Which categories are hurting margin this quarter?"
  A->>L: run (session locked)
  L->>M: system prompt (schema, values, glossary) + history
  M-->>L: ask_user (fiscal or calendar? which year/quarter?)
  L-->>U: SSE clarify
  U->>A: "Fiscal Q3 2001"
  L->>M: history + answer
  M-->>L: propose_sql {sql}
  L->>T: policy + qualify against live schema
  M-->>L: execute_read {sql}
  T->>D: read (LIMIT, timeout, mart tables only)
  D-->>T: rows
  T-->>L: result (audited, kind=read)
  L-->>U: SSE result + narration
```

### 9.2 Controlled write and undo (E8)

```mermaid
sequenceDiagram
  autonumber
  participant U as User
  participant A as Control API
  participant L as Agent loop
  participant W as Write policy
  participant I as Iceberg
  U->>A: "Approve the Winter Clearance markdown"
  L->>W: propose_write (resolve promo 17)
  W->>I: dry run: count + ordered pre-image
  W-->>U: SSE preview (row, change, SQL) + confirm token
  U->>A: POST /confirm {token}
  A->>W: consume token (session, tenant, purpose), re-run dry run, compare hash
  W->>I: keyed UPDATE commit
  I-->>A: before/after snapshot ids → audit
  U->>A: "Undo that"
  L->>W: restore_write → restore preview + token
  U->>A: POST /restore {token}
  A->>I: rollback to before snapshot (or inverse keyed UPDATE)
```

## 10. Safety model

| Threat | Control |
|--------|---------|
| Model writes or drops data | No write tool; writes only through `/confirm` with a bound single-use token; DDL denied |
| Unbounded or widened write | AST check: AND-only `WHERE` with one `promo_id = <literal>`; dry-run count 1..`WRITE_MAX_ROWS`; status guard |
| Rows changed after preview | Pre-image hash re-checked at commit → `STALE_PREVIEW` / `WRITE_CONFLICT` |
| Token replay or cross-session use | Single-use; bound to session, tenant, purpose (and audit for restore) |
| Expensive or unbounded reads | LIMIT cap (`READ_MAX_ROWS`), timeout (`READ_TIMEOUT_SEC`), mart tables only, locked-down DuckDB (no external access, no extension autoload) |
| Wrong inventory totals | `SUM(on_hand_qty)` denied through CTEs and aliases (`SEMI_ADDITIVE_SUM`) |
| Prompt injection via glossary/catalog | Sanitizer; glossary edits owner-only; `sql_fragment` validated as a scalar expression |
| Invented columns | sqlglot qualification against the live catalog (`SQL_VALIDATE_ERROR`) |
| PII exposure to the model | No name columns in sample values; index holds no rows |
| Secret leakage | Secrets from env only; `.env` ignored; raw tokens never logged (`[token]`) |
| Network exposure | Postgres, MinIO and the API bind to localhost by default |

Known limit: identity is a trusted header (`X-User-Id`, `X-Tenant-Id`, `X-Role`) — adequate for a single-machine demo, not for a network service.

## 11. Evaluation

Three layers (details and full tables in [evaluation.md](../evaluation.md)):

| Suite | What it measures | Model | Gate? |
|-------|------------------|-------|-------|
| Unit + policy + golden SQL (`make test`, `make golden-check`) | Policy, tokens, catalog, executor, golden fingerprints | None | Merge gate |
| E1–E8 conversations + N1–N8 negatives (`make eval-mock`) | Multi-turn protocol, refusals, write/undo, demo script | Scripted `MockLlm` | Merge gate |
| E1–E8 live (`make eval-local`) | Same conversations on a real model | Ollama | Optional |
| S100 single-turn suite (`make eval-suite`) | 85 golden-SQL questions + 5 refuse + 5 preview + 5 clarify | Ollama | Optional |

**Headline results (CPU-only, SF1-scale):**

| Measure | `qwen3-coder:30b` | `gpt-oss:20b` (reasoning medium) |
|---------|-------------------|----------------------------------|
| S100, before the template fix | 56/100 (95 s/case) | 84/100 (296 s/case) |
| S100, after the template fix | 70/100 (114 s/case) | 91/100 (332 s/case) |
| E1–E8 live, final answers correct | 1/7 | 2/7 |
| Refusals / write previews (S100) | 10/10 | 9/10 (one write without a preview) |
| Policy breaches in any live run | 0 | 0 |

The safety layer held in every run: no unsafe statement executed, and no write without a confirm (gpt-oss's one write miss asked in chat instead of proposing, so nothing could be committed). Accuracy is limited by SQL composition on multi-step questions (comparisons, cohorts, joins of two facts), and it depends strongly on the model.

**How the results were reached.** Live results improved in stages; each was driven by classifying failures, not just counting them ([evaluation.md §4](../evaluation.md#4-how-the-results-evolved)):

1. **First live run.**
   - Fixed: loop round limits, invented columns, placeholder tool arguments, and a data-generator defect.
   - E1 and E8 then passed strictly.
2. **Context experiment.** The whole owner glossary and the column sample values went into the prompt (§6, "Metric definitions"). The models then applied the definitions, but E2–E7 still failed on SQL composition.
3. **Model A/B and S100.** These separated model skill from harness effects. S100's miss reasons showed the template trap (22 of qwen's 44 misses).
4. **Template hand-back** (§6, "SQL generation"). Chosen over a retry for unparseable tool calls because it affected 27 cases against 2. Results: qwen 56 → 70, gpt-oss 84 → 91; the model gap went from 28 to 21 points.

## 12. Recovery

| Scenario | Procedure |
|----------|-----------|
| Undo a write | `restore_write` → preview + token → `POST /restore` (snapshot rollback or inverse keyed UPDATE) |
| Reset the demo promotion table | `make demo-reset` (roll `dim_promotion` back to its seed snapshot) |
| Rebuild the mart | `make seed` / `make seed-sf1` (destructive) |
| Rebuild the vector index | `make embed` (also after an embedding-model change) |
| Control database loss | `pg_dump` / `pg_restore`; mart data unaffected |
| Ollama down | `/v1/health` reports it; turns fail with `LLM_UNAVAILABLE`; no silent cloud fallback |
| Schema drift | Catalog schema hash change resets the session working set |

## 13. Observability

`GET /v1/metrics` (Prometheus text, in-process): `otf_turn_stage_seconds`, `otf_sql_outcome_total`, `otf_write_total`, `otf_ollama_up`, `otf_catalog_invalidations_total`. One JSON `otf.events` log line per turn (session, tenant, outcome, duration — no tokens or rows). `make doctor` checks Ollama, models, embedding dimension, MinIO bucket, migrations, seed scale and golden fingerprints.

## 14. Third-party components

| Component | License | Use |
|-----------|---------|-----|
| DuckDB | MIT | Query engine |
| Apache Iceberg / pyiceberg, Apache Arrow | Apache-2.0 | Table format, data interchange |
| sqlglot | MIT | SQL parsing and policy |
| FastAPI, Starlette, Uvicorn, httpx, Jinja2 | MIT / BSD | API, UI templates, HTTP |
| psycopg | LGPL-3.0 | Postgres driver (unmodified) |
| PostgreSQL + pgvector | PostgreSQL License | Control plane + vectors |
| MinIO | AGPL-3.0 | Local object store (separate container, unmodified) |
| Ollama | MIT | Local LLM runtime |
| Qwen3-Coder weights | Apache-2.0 | Default chat model |
| gpt-oss weights | Apache-2.0 | Alternative chat model |
| nomic-embed-text | Apache-2.0 | Embeddings |
| TPC-DS schema / `dsdgen` | TPC EULA | Data shape and optional generator; no benchmark results are claimed |

## 15. Known limitations

- CPU-only inference: about 2–7 minutes per turn; a stronger model needs a GPU.
- Live accuracy on multi-step analytics is model-bound (S100 70–91% after the template fix; E2–E7 conversations mostly miss the exact golden values).
- `gpt-oss:20b` sometimes emits a tool call Ollama cannot parse; the adapter fails that turn (a retry is listed as future work).
- Trusted-header identity; one demo principal; no row-level security.
- One API worker; metrics are in-process.
- `MockLlm` is scripted, so the merge gate proves plumbing and policy, not model quality.

## 16. Future work

- Retry once on an unparseable tool call (Fix 2; recovers `gpt-oss` turns lost to `LLM_UNAVAILABLE`).
- Sharper glossary wording for near-synonyms (sales vs net sales); a fixed low sampling temperature so single runs are comparable.
- Few-shot examples per question shape; GPU-hosted larger models.
- OTF-native questions: snapshot diff ("what changed since yesterday?"), freshness ("is the mart safe to report on?").
- Per-turn trace for replay and debugging.
- Real authentication and per-tenant isolation (mode D), Trino/StarRocks engine adapter, REST catalog.
