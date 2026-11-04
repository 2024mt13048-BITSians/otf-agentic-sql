# Low-Level Design: otf-agentic-sql

**Feature slug**: `otf-agentic-sql`  
**Authors**: Venkata Jinka (author); manager (informal reviewer) — internal POC  
**HLD reference**: `generated-docs/hld/otf-agentic-sql/HLD.md`  
**Status**: Draft — 2026-09-03  
**Production status**: Not in production — internal proof of concept  
**Existing LLDs found**: 1 (`generated-docs/lld/otf-agentic-sql/LLD.md` — updated in place)  
**Integration limitations**: No Jira epic (user confirmed **none** for this POC). Scorecard is local (no Confluence). HLD is **Draft**; LLD proceeds because `/sdlc-generate-lld` was invoked after HLD generation.

### Revision history

| Date | Author | Summary of change |
|------|--------|-------------------|
| 2026-09-03 | Venkata Jinka | Initial LLD from draft HLD + data-strategy mart |
| 2026-09-03 | Venkata Jinka | In-place refresh: class diagram, glossary seed, E1/E8 golden SQL sketches |
| 2026-09-03 | Venkata Jinka | Manager alignment: E1–E8 scenarios live; ADR 0003/0004 Accepted; conflicts cleared |
| 2026-11-01 | Venkata Jinka | Phase 6a: restore requires `confirm_token` (`restore_write` tool), preview `kind`, bound tokens (`purpose`, `audit_id`), dry-run preview hash, `propose_sql {intent, sql?}`, `propose_write {intent, promo_id?, action?, owner?}` |

### Approvals

| Role | Approved by | Date | Comments |
|------|-------------|------|----------|
| Author | | | Internal POC |
| Manager (informal) | | | |

---

## Background

This LLD turns the draft HLD into implementable modules, contracts, schemas, policy algorithms, recovery scripts, config keys, and tests for a **greenfield** repo (no application packages exist yet). Paths below are **targets** to create.

**HLD posture:** Draft, not formally approved. Assumptions used here (also close HLD open questions):

| Assumption | Choice in this LLD |
|------------|-------------------|
| Iceberg catalog | **Filesystem / warehouse root on MinIO** (Hadoop-style via pyiceberg + S3); REST later |
| Agent loop | **Hand-rolled tool loop** (no LangGraph dependency in POC) |
| First demo scale | **TPC-DS SF1** (`TPC_DS_SCALE=1`); SF10 is opt-in |
| LLM | **Ollama only**; no cloud fallback |
| Eval | **E1–E8** primary (`scenarios/enterprise-retail-e1-e8.md`); S1–S7 archive |
| Write allow-list | **`dim_promotion.status`** (`draft`→`approved`) and **`dim_promotion.owner`** |

**Conflicts resolved (2026-09-03 manager alignment):** scorecard + scenarios now point at E1–E8; ADR 0003/0004 **Accepted**. Remaining: implement `eval/golden/*.sql` in Phase 1.

---

## HLD traceability

| HLD anchor (section or component) | LLD section(s) |
|-----------------------------------|----------------|
| Architecture / four planes | Component inventory; Platform |
| UI architecture | Control API + Chat; External API |
| Technology summary | Platform; Configuration |
| Contract index | Classes/contracts; RPC schemas |
| Agent + tools + Ollama | Algorithms (tool loop, SQL validate); LLM |
| Policy + execution | Policy algorithm; Data model (Iceberg) |
| Semantic / RAG | Semantic index; Data model (pgvector) |
| Recovery and restore | Recovery and Restore Implementation |
| Test strategy | Test plan |
| Deployment / observability goals | Configuration; Observability |
| Warehouse TPC-DS / E1–E8 | Data model (mart); Test plan E2E |
| Open questions (catalog, loop, SF) | Background assumptions; this LLD |

---

## Requirements

Technical / whitebox IDs:  
[`sdlc-context/plans/otf-agentic-sql/requirements-scorecard.md`](../../../sdlc-context/plans/otf-agentic-sql/requirements-scorecard.md)  
(Do not paste body.)

**Requirement IDs covered (POC implementation):**  
BB-01–BB-11, BB-15 (via E1–E8), BB-20–BB-25; WB-UI-01–04; WB-API-01–02; WB-AG-01–04; WB-SEM-01–05; WB-CAT-01–02; WB-EX-01–02; WB-POL-01, WB-POL-02, WB-POL-04 (DDL/unbounded/S5-style bans as generic deny); WB-CTL-01–04; WB-WH-01–02 **as mart E1–E8, not S1–S7**; WB-EV-01 **as E1–E8**; WB-EV-02–03; WB-LLM-01–04 **with Ollama-only runtime**.

**Explicitly not implemented in this LLD slice:** BB-13, BB-14, BB-16–BB-19; WB-AG-05, WB-AG-06, WB-POL-03.

---

## Scope and component coverage

**Single LLD** covering all HLD components. No split documents.

In scope: Compose stack, control Postgres, Iceberg mart on MinIO, DuckDB executor, policy, semantic index, hand-rolled agent, FastAPI, HTMX chat, eval harness.

Out of scope: LangGraph, REST Iceberg catalog, cloud LLM, SF100, multi-tenant RLS enforcement, Delta/Hudi, Trino.

---

## Component inventory

| Module / package | File(s) (illustrative) | Role in this change |
|------------------|------------------------|---------------------|
| `apps/chat/` | `templates/`, `static/` | HTMX chat, working set, confirm modal |
| `services/control_api/` | `main.py`, `routes/sessions.py`, `routes/health.py`, `routes/glossary.py` | HTTP + SSE |
| `services/agent/` | `loop.py`, `skills.py`, `narrate.py` | Tool loop, skill select, narration |
| `services/agent/llm/` | `adapter.py`, `openai_compat.py`, `profiles.py` | Ollama `/v1` |
| `services/agent/tools/` | `catalog_tools.py`, `sql_tools.py`, `write_tools.py`, `clarify.py` | Bound tools |
| `services/semantic/` | `index.py`, `embed.py`, `glossary.py`, `sanitize.py` | Hybrid RAG |
| `services/catalog/` | `iceberg_catalog.py` | list/describe/snapshots |
| `services/policy/` | `sql_policy.py`, `write_policy.py`, `limits.py` | Server-side gates |
| `services/execution/` | `duckdb_exec.py` | EXPLAIN / read / write |
| `services/control_store/` | `models.py`, `repo.py`, `tokens.py` | Postgres access |
| `warehouse/` | `seed.py`, `sql/views.sql`, `docs/column-dictionary.md` | TPC-DS → business mart |
| `eval/` | `golden/*.sql`, `test_golden.py`, `test_conversations.py` | Gates |
| `deploy/` | `compose.yaml` | Local topology |
| `contracts/` | `openapi.yaml`, `tools.schema.json` | Authoritative HTTP + tools |

---

## Reference Implementation Assumptions

| Assumption from Reference | Source | Valid for POC? | Impact if Invalid | Mitigation |
|---------------------------|--------|----------------|-------------------|------------|
| DuckDB can query Iceberg on S3/MinIO | DuckDB Iceberg extension | Partial (version-sensitive) | Reads fail | Pin DuckDB + extension; smoke `make seed` |
| pyiceberg Hadoop/S3 catalog is enough | pyiceberg | Yes for POC | Snapshot ops awkward | Single warehouse root; no multi-catalog |
| sqlglot can parse DuckDB SQL | sqlglot | Partial | Policy bypass if parse fails | **Fail closed** on parse error |
| Ollama `/v1/chat/completions` + tools | Ollama OpenAI compat | Partial (model tag) | Empty tool_calls | Health check; repair-once; mock CI |
| pgvector cosine search | Postgres pgvector | Yes | Bad retrieval | Rebuild index; k small (8) |
| TPC-DS dsdgen / DuckDB tpcds | TPC tools | Yes | Seed blocked | Document DuckDB `tpcds` fallback |
| HMAC confirm tokens | Common web pattern | Yes | Replay writes | TTL + single-use + preview hash |
| SSE from FastAPI | Starlette | Yes | UI stalls | Heartbeat comments |

---

## Classes, interfaces, and contracts

### Module sketch

```text
ControlAPI
  SessionService → ControlStore
  TurnService → AgentLoop
  ConfirmService → WritePolicy + Executor

AgentLoop
  LlmAdapter.complete(messages, tools)
  ToolRegistry.dispatch(name, args)  # never raw SQL to engine except via policy tools

SqlPolicy.analyze(sql) → Allow | Deny(reason)
WritePolicy.authorize(sql, token, principal) → Allow | Deny
DuckdbExecutor.execute_read | execute_write | explain
IcebergCatalog.list_tables | describe_table | snapshots
SemanticIndex.search | invalidate(catalog_version)
```

```mermaid
classDiagram
  class ControlAPI {
    POST_sessions()
    POST_turns() SSE
    POST_confirm()
    GET_health()
  }
  class AgentLoop {
    run(session, text)
  }
  class LlmAdapter {
    complete(messages, tools)
    embed(texts)
  }
  class ToolRegistry {
    dispatch(name, args)
  }
  class SqlPolicy {
    analyze(sql)
  }
  class WritePolicy {
    authorize(sql, token)
  }
  class DuckdbExecutor {
    execute_read()
    execute_write()
    explain()
    rollback_table()
  }
  class SemanticIndex {
    search()
    invalidate()
  }
  class IcebergCatalog {
    list_tables()
    describe_table()
  }
  ControlAPI --> AgentLoop
  AgentLoop --> LlmAdapter
  AgentLoop --> ToolRegistry
  ToolRegistry --> SqlPolicy
  ToolRegistry --> SemanticIndex
  ToolRegistry --> IcebergCatalog
  ControlAPI --> WritePolicy
  WritePolicy --> DuckdbExecutor
```

### Authoritative contract artifacts

| Artifact | Repo path |
|----------|-----------|
| HTTP OpenAPI 3 | `contracts/openapi.yaml` *(create with implementation)* |
| Tool JSON Schema | `contracts/tools.schema.json` |
| Control DDL | `services/control_store/migrations/001_init.sql` |
| Mart views / comments | `warehouse/sql/mart.sql` |
| Column dictionary | `warehouse/docs/column-dictionary.md` |
| Golden SQL | `eval/golden/e1.sql` … `e8.sql` |

### Interaction style (queues vs RPC)

**Synchronous HTTP + SSE** for turns. No message bus in POC. In-process function calls from API → agent → tools. Ollama is **sync HTTP** (async client with timeout). Iceberg/DuckDB are in-process on the API worker (**one worker** to avoid DuckDB multi-process fights).

### External API (REST)

Base path `/v1`. Auth: header `X-User-Id` + `X-Tenant-Id` (POC: defaults `analyst` / `demo`). No JWT.

| Operation | Path / method | Request | Response | Idempotency | Notes |
|-----------|---------------|---------|----------|-------------|-------|
| Create session | `POST /v1/sessions` | `{tenant_id, user_id}` | `{session_id}` | Client may retry; unique `(tenant_id, session_id)` | |
| Post turn | `POST /v1/sessions/{id}/turns` | `{text}` | `text/event-stream` | Not idempotent | Events below |
| Confirm write | `POST /v1/sessions/{id}/confirm` | `{confirm_token}` | `{status, rowcount, before_snapshot_id, after_snapshot_id, audit_id, row_keys}` | Token **single-use** → second call `409` | Token must be bound to this session + tenant, `purpose=write` (else `403 TOKEN_BINDING`, token stays usable); dry run re-checked at commit (`409 STALE_PREVIEW` / `WRITE_CONFLICT`) |
| Working set | `GET /v1/sessions/{id}/working-set` | — | `{tables[], assumptions[]}` | GET | |
| Glossary upsert | `PUT /v1/glossary/terms/{term_id}` | term body | `{term_id}` | Upsert by id | Owner only (`X-Role: owner`) |
| Glossary list | `GET /v1/glossary/terms` | — | `{terms[]}` | GET | |
| Health | `GET /v1/health` | — | `{ok, ollama, postgres, minio, llm_model}` | GET | `ok=false` if Ollama down |
| Undo last write | `POST /v1/sessions/{id}/restore` | `{confirm_token, audit_id?}` — **`confirm_token` required** | same as confirm + `mode` (`rollback`\|`inverse`), `status: restored` | Restore token single-use | Preview first via a turn (`restore_write` → preview `kind: restore` + token, `purpose=restore`). Missing token → `400 TOKEN_REQUIRED`; already restored → `409 NOTHING_TO_RESTORE` |

**SSE event types** (`event:` field): `progress` `{stage}`, `text` `{delta}`, `clarify` `{questions[]}`, `preview` `{kind, nl, sql, table, rowcount, confirm_token, preview_rows, columns, mode?, audit_id?}` (`kind` = `write`|`restore`; the UI posts `write` to `/confirm` and `restore` to `/restore`), `result` `{columns, rows, sql}`, `error` `{code, message}`, `done` `{}`.

Synthetic example turn body: `{ "text": "Which categories hurt margin this quarter?" }`.

### Tools (agent → system)

| Tool | Args (one line) | Returns |
|------|-----------------|--------|
| `list_tables` | `{namespace?}` | `{tables:[{name, owner, tags, description}]}` |
| `describe_table` | `{table}` | `{columns, partitions, comments, snapshot_id}` |
| `search_semantics` | `{query, k?}` | `{hits:[{kind, text, score, table?}]}` |
| `propose_sql` | `{intent, sql?}` | `{sql, notes[], slots, assumptions[]}` or `{clarify}` — **does not execute**. No `sql`: glossary-template slot filling (metric, group, fiscal/calendar year+quarter) merged over session slots; with `sql`: policy check. Both qualified with sqlglot against the live catalog (`SQL_VALIDATE_ERROR`); else `UNSUPPORTED_INTENT` |
| `explain_sql` | `{sql}` | `{plan_text, partition_note}` |
| `execute_read` | `{sql}` | `{columns, rows}` or error — policy first |
| `propose_write` | `{intent, promo_id?, action?, owner?}` | `{kind: write, preview_rows, sql, confirm_token, table, rowcount}` or `{clarify}` (ambiguous promo) — resolves the promo from id / name; dry-run count must be 1..`WRITE_MAX_ROWS` |
| `execute_write` | `{confirm_token}` | **Not exposed to the model** — only Control API confirm |
| `ask_user` | `{questions:[{id, prompt, choices?}]}` | waits for next user turn |
| `restore_write` | `{audit_id?}` (default: latest write in the session) | `{kind: restore, mode, audit_id, preview_rows, sql, confirm_token}` — snapshot rollback if the table's current snapshot == audit `after_snapshot_id`, else inverse keyed UPDATE; `NOTHING_TO_RESTORE` if already restored. Confirm via `POST /restore` only |

**Invariant:** the LLM **cannot** call `execute_write`. Confirm HTTP is the only mutation entry.

### Internal / events

| Topic / channel | Producer | Consumer | Schema version | Semantics |
|-----------------|----------|----------|----------------|-----------|
| `query.executed` | Executor | Control store insert | v1 | At-least-once insert after success; no bus |
| `mutation.committed` | Executor | Control store insert | v1 | After Iceberg commit only |
| `catalog.version` | Catalog | Semantic invalidate | v1 | In-process callback |

Ordering: per `session_id` turns are **serial** (session row lock). No cross-session ordering.

### API and Service Consumer Impact Analysis

| Consumer Type | Consumer | Interface Used | Impact of Change | Validation Required |
|---------------|----------|----------------|------------------|---------------------|
| API Client | Chat UI | REST + SSE | Large (only client) | Contract + manual E8 |
| API Client | Eval harness | REST | Large | `eval/` HTTP tests |
| Database Reader | Agent, policy, semantic, API | Postgres control tables | Large | Migrations + repo tests |
| Database Reader | DuckDB | Iceberg mart | Large | Golden SQL |
| Event Consumer | *(none external)* | audit rows | Insert-only | Audit tests |
| Internal Service | Policy ← Agent tools | in-process | Large | Unit deny suite |
| Internal Service | Ollama | `/v1` | Medium | Health + mock in CI |

### Consumer Validation Implementation Plan

- **Chat UI:** Playwright or manual checklist: E1 clarify + E8 confirm; UI never holds MinIO/Ollama URLs.  
- **Eval:** CI `make test` + `make eval-mock`; `make eval-local` optional.  
- **Golden SQL:** run after every mart change.  
- **Policy:** parameterized deny cases (unbounded UPDATE, DDL, missing token).  
- **Semantic:** inject catalog version bump → warm pack empty.

---

## Data model

### Persistent state — control Postgres

All tables include `tenant_id TEXT NOT NULL`. POC tenant `demo`.

```sql
-- synthetic; authoritative copy: services/control_store/migrations/001_init.sql

CREATE TABLE sessions (
  session_id UUID PRIMARY KEY,
  tenant_id TEXT NOT NULL,
  user_id TEXT NOT NULL,
  catalog_version TEXT,
  working_set JSONB NOT NULL DEFAULT '{"tables":[],"assumptions":[]}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE messages (
  message_id UUID PRIMARY KEY,
  session_id UUID NOT NULL REFERENCES sessions(session_id),
  tenant_id TEXT NOT NULL,
  role TEXT NOT NULL, -- user|assistant|tool
  body JSONB NOT NULL, -- assistant: {text, tool_calls[]}; tool: {tool_call_id, name, content}; tokens → [token]
  seq BIGSERIAL, -- replay order (002_phase6a)
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE audit_log (
  audit_id UUID PRIMARY KEY,
  tenant_id TEXT NOT NULL,
  session_id UUID,
  principal TEXT NOT NULL,
  kind TEXT NOT NULL, -- read|write|restore
  sql_text TEXT NOT NULL, -- may be redacted
  rowcount INT,
  duration_ms INT,
  before_snapshot_id TEXT,
  after_snapshot_id TEXT,
  table_name TEXT,
  row_keys JSONB,
  llm_provider TEXT,
  llm_model TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE confirm_tokens (
  token_hash TEXT PRIMARY KEY, -- sha256 of raw token
  tenant_id TEXT NOT NULL,
  session_id UUID NOT NULL,
  preview_hash TEXT NOT NULL, -- sha256(canonical SQL + "\n" + sha256(pre-image rows JSON)); restore: sha256(mode, audit, that hash)
  sql_text TEXT NOT NULL,
  purpose TEXT NOT NULL DEFAULT 'write', -- write|restore (002_phase6a)
  audit_id UUID, -- restore: the write audit being undone
  expires_at TIMESTAMPTZ NOT NULL,
  consumed_at TIMESTAMPTZ
);

CREATE TABLE glossary_terms (
  term_id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL,
  term TEXT NOT NULL,
  definition TEXT NOT NULL,
  sql_fragment TEXT, -- optional; owner-authored
  tables TEXT[] NOT NULL DEFAULT '{}',
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE write_allow_list (
  tenant_id TEXT NOT NULL,
  table_name TEXT NOT NULL,
  column_name TEXT NOT NULL,
  allowed_values JSONB, -- e.g. status transitions
  PRIMARY KEY (tenant_id, table_name, column_name)
);

CREATE TABLE semantic_chunks (
  chunk_id UUID PRIMARY KEY,
  tenant_id TEXT NOT NULL,
  kind TEXT NOT NULL, -- catalog|glossary|playbook
  ref TEXT,
  body TEXT NOT NULL,
  embedding VECTOR(768), -- nomic-embed-text dimension; confirm at impl
  catalog_version TEXT
);
-- ivfflat / hnsw index on embedding (LLD: CREATE INDEX at seed)
```

**Confirm token (raw):** 32-byte urlsafe secret; only hash stored. Client sees raw once in `preview` event.

### Persistent state — Iceberg mart (business names)

Namespace `mart`. Physical load may land TPC-DS names under `raw` then `CREATE VIEW` / CTAS into `mart`.

| Table | Grain | Key columns (implement) |
|-------|--------|-------------------------|
| `fact_store_sales` | ticket line | `sale_date`, `store_id`, `item_id`, `customer_id`, `promo_id`, `quantity`, `net_paid`, `cost`, `ext_sales` |
| `fact_store_returns` | return line | `return_date`, `store_id`, `item_id`, `ticket_ref`, `return_amt`, `return_qty` |
| `fact_inventory` | item × warehouse × date | `inv_date`, `warehouse_id`, `item_id`, `on_hand_qty` |
| `dim_date` | day | `date_key`, `cal_date`, `fiscal_year`, `fiscal_quarter`, `fiscal_week`, `iso_week` |
| `dim_store` | store | `store_id`, `store_name`, `region`, `open_date`, `close_date` |
| `dim_item` | SKU current | `item_id`, `item_name`, `category`, `brand`, `class` |
| `dim_customer` | customer | `customer_id`, `segment` |
| `dim_promotion` | promo | `promo_id`, `promo_name`, `status`, `owner`, `start_date`, `end_date`, `mechanic` |
| `dim_warehouse` | warehouse | `warehouse_id`, `region` (needed for E5) |

Partition facts by `days(sale_date)` / `days(inv_date)` analog. Full dictionary → `warehouse/docs/column-dictionary.md` at seed time (not duplicated here).

**Unknown member:** facts may use `customer_id = -1` / `promo_id = 0` for “none”.

**Glossary seed (owner-authored; `make embed` indexes these):**

| term_id | term | definition (agent must use) |
|---------|------|-----------------------------|
| `margin` | gross margin pct | `(SUM(net_paid) - SUM(cost)) / NULLIF(SUM(net_paid),0)` on `fact_store_sales` |
| `net_sales` | net sales | `SUM(net_paid)` minus matching `fact_store_returns.return_amt` when returns in scope |
| `same_store` | same-store | stores with `open_date` before both period starts and `close_date` null or after both ends |
| `weeks_of_supply` | weeks of supply | `AVG(on_hand_qty)` at item×warehouse×day grain / (avg weekly units sold); **never** `SUM(on_hand_qty)` across days |
| `fiscal_period` | fiscal quarter | `dim_date.fiscal_year` + `fiscal_quarter`; clarify vs calendar before aggregating |
| `markdown` | markdown promo | `dim_promotion.mechanic = 'markdown'` (map TPC-DS promo flags in `mart.sql`) |

**Golden SQL sketches** (authoritative files `eval/golden/e1.sql`, `e8.sql` — synthetic filters):

```sql
-- e1: margin by category, fiscal Q3 of a seed year (clarify year in conversation)
SELECT i.category,
       (SUM(s.net_paid) - SUM(s.cost)) / NULLIF(SUM(s.net_paid), 0) AS margin_pct
FROM mart.fact_store_sales s
JOIN mart.dim_item i ON i.item_id = s.item_id
JOIN mart.dim_date d ON d.date_key = s.sale_date
WHERE d.fiscal_year = 2001 AND d.fiscal_quarter = 3
GROUP BY i.category
ORDER BY margin_pct ASC
LIMIT 500;
```

```sql
-- e8: keyed promo approve (must be issued only after confirm_token)
UPDATE mart.dim_promotion
SET status = 'approved'
WHERE promo_id = 17 AND status = 'draft';
```

### Invariants and consistency

- Control vs Iceberg: **no distributed transaction**. Audit `mutation.committed` only **after** Iceberg commit succeeds. If audit insert fails, log `AUDIT_LAG` and retry (best-effort); table data is source of truth.  
- `confirm_tokens`: `consumed_at IS NULL` XOR usable; `expires_at > now()`.  
- `write_allow_list` is the only write surface; seed one row set for `dim_promotion`.  
- `semantic_chunks.embedding` must match `EMBEDDING_MODEL`; mismatch → rebuild.  
- Inventory: application glossary forbids `SUM(on_hand_qty)` across dates; policy **warning** via SQL heuristic (optional); eval golden is authoritative.  
- `dim_promotion.status` allowed transition: `draft` → `approved` only (WB-POL-02 analog).

### RPC and message schemas

Tool args/returns: `contracts/tools.schema.json`. SSE payloads: `contracts/openapi.yaml` `components.schemas`. Version field `api_version: "1"` on JSON bodies.

### Caching

- Warm session pack: in `sessions.working_set` JSONB + memory on the worker; TTL = session.  
- Catalog describe: in-memory LRU 128, key `(tenant_id, table, catalog_version)`.  
- No cache of query results (stale KPI risk).

### Migrations

1. `001_init.sql` control schema.  
2. `make seed` Iceberg mart (destructive reset allowed in POC).  
3. `make embed` fills `semantic_chunks`.  
No dual-write. Rollback = restore Postgres dump + reseed Iceberg.

---

## Concurrency and ordering

- **One FastAPI worker** (`UVICORN_WORKERS=1`) so DuckDB is single-threaded access.  
- Per `session_id`: `SELECT … FOR UPDATE` on `sessions` for the duration of a turn/confirm.  
- Confirm consume: `UPDATE confirm_tokens SET consumed_at=now() WHERE token_hash=$1 AND consumed_at IS NULL AND expires_at>now() RETURNING *` — atomic.  
- Iceberg writes: one commit at a time per table in POC (queue in-process).  
- SSE: no interleaving events from two turns.  
- Idempotency: confirm token is the idempotency key for writes.

---

## Key algorithms and workflows

### SQL policy (`sql_policy.py`)

1. Parse with sqlglot (DuckDB dialect). Fail closed → `SQL_PARSE_ERROR`.  
2. Single statement only.  
3. If `INSERT/DELETE/DROP/ALTER/CREATE/TRUNCATE/COPY/ATTACH` → deny `DDL_OR_FORBIDDEN`.  
4. If `SELECT` / `EXPLAIN`: inject `LIMIT` if missing (`READ_MAX_ROWS`, default 500); timeout `READ_TIMEOUT_SEC` (60).  
5. If `UPDATE`/`MERGE`: hand to write policy (must not run here without token).  
6. Optional: reject `SUM` on `fact_inventory.on_hand_qty` with `SEMI_ADDITIVE_SUM` (deny or warn — **deny in eval**, warn in chat + glossary). **POC: deny** for `fact_inventory` + `SUM` without `GROUP BY` date grain check — keep simple: deny any `SUM(on_hand_qty)`.

### Write policy

Allow iff all true:

- Statement is `UPDATE` or `MERGE`.  
- Target table/columns ⊆ `write_allow_list`.  
- Status transition for `status` column is `draft`→`approved` only (predicate on SET and WHERE).  
- WHERE includes equality on primary key (`promo_id = $literal`) — **no** missing WHERE; **no** `WHERE true`; rowcount from preview `<= WRITE_MAX_ROWS` (default 20).  
- Valid unused confirm token matching `preview_hash`.

### Tool loop (hand-rolled)

```
messages = [system, history, user]
for i in 1..MAX_TOOL_ROUNDS (local_default=6):
  resp = llm.complete(messages, tools)
  if resp.invalid_json: one repair message; continue
  if resp.tool_calls:
    for call in calls:
      if call.name == execute_write: return error TOOL_FORBIDDEN
      result = dispatch(call)
      messages.append(tool result)
    continue
  if resp.ask_user: emit clarify; stop
  emit text; stop
if exceeded: emit error LOOP_LIMIT
```

System prompt: never invent columns; use glossary for metrics; prefer `ask_user` once.

### Semantic search

Embed query via Ollama embeddings. `ORDER BY embedding <=> $q LIMIT k`. Filter `tenant_id`. Hybrid: if session `working_set.tables` non-empty, boost chunks whose `ref` is in that set or one-hop neighbors (join graph from catalog FKs, static JSON `warehouse/join_graph.json`).

Deepen: on `SQL_VALIDATE_ERROR` or empty result, `describe_table` + capped `SELECT DISTINCT col LIMIT 20` through **execute_read** (not indexer).

### Prompt sanitization

Strip/neutralize instruction-like substrings in comments/glossary before LLM (`ignore previous`, `system:`) — replace with `[filtered]`. Do not index raw comments without sanitize.

### Diagrams — read path with errors

```mermaid
sequenceDiagram
  autonumber
  participant U as UI
  participant API as Control API
  participant L as AgentLoop
  participant O as Ollama
  participant P as SqlPolicy
  participant E as DuckDB

  U->>API: POST /turns
  API->>API: lock session
  API->>L: run
  L->>O: complete
  alt invalid tool JSON
    L->>O: repair once
  else LOOP_LIMIT
    L-->>U: error LOOP_LIMIT
  end
  L->>P: execute_read(sql)
  alt parse/DDL/unbounded
    P-->>U: error POLICY_DENY
  else timeout/OOM
    E-->>U: error EXEC_TIMEOUT
  else ok
    E-->>U: result SSE
  end
```

### Diagrams — write path with errors

```mermaid
sequenceDiagram
  autonumber
  participant U as UI
  participant API as API
  participant WP as WritePolicy
  participant E as DuckDB

  U->>API: preview via turn
  API-->>U: preview + token
  U->>API: POST /confirm
  alt token missing/expired/used
    API-->>U: 409 TOKEN_INVALID
  else policy deny
    WP-->>U: 403 POLICY_DENY
  else Iceberg commit fail
    E-->>U: 500 WRITE_FAIL (no audit success)
  else ok
    E-->>U: 200 + snapshot ids
  end
```

---

## Error handling

| Condition | Code / category | User-facing? | Retriable? | Remediation |
|-----------|-----------------|--------------|------------|-------------|
| Ollama down | `LLM_UNAVAILABLE` | Yes | Yes after start Ollama | `/v1/health` |
| Bad tool JSON after repair | `LLM_SCHEMA` | Yes | No | ask_user / rephrase |
| SQL parse / validate | `SQL_VALIDATE_ERROR` | Yes | No | clarify; describe_table |
| Policy deny | `POLICY_DENY` | Yes (reason enum) | No | change request |
| Token invalid | `TOKEN_INVALID` | Yes | No | new preview |
| Read timeout | `EXEC_TIMEOUT` | Yes | Yes with narrower filter | add date predicate |
| Write commit fail | `WRITE_FAIL` | Yes | Maybe | check MinIO; no partial |
| Session not found | `NOT_FOUND` | Yes | No | new session |
| Forbidden tool | `TOOL_FORBIDDEN` | No (log) | No | — |
| Semi-additive SUM | `SEMI_ADDITIVE_SUM` | Yes | No | use AVG / grain |
| Confirm / restore without a token | `TOKEN_REQUIRED` (400) | Yes | No | preview first |
| Token from another session / tenant / purpose / audit | `TOKEN_BINDING` (403) | Yes | No | token stays usable in its own session |
| Token already consumed | `TOKEN_REUSED` (409) | Yes | No | new preview |
| Rows changed since the preview | `STALE_PREVIEW` (409) | Yes | Yes after a new preview | preview again |
| Write matches 0 rows / applied ≠ dry-run count | `WRITE_CONFLICT` (409) | Yes | Yes after a new preview | preview again; never `committed` |
| Undo with nothing (left) to restore | `NOTHING_TO_RESTORE` (409 on `/restore`; tool error from `restore_write`) | Yes | No | — |
| No template / tool for the request | `UNSUPPORTED_INTENT` (tool error) | Yes | No | rephrase or supply `sql` |
| `promo_id` not in `dim_promotion` | `UNKNOWN_PROMO` (tool error) | Yes | No | name the promotion |

HTTP: 400 validate, 403 policy, 409 token, 503 LLM/deps, 500 unexpected (no stack to client). HTTP error bodies are `{"detail": {"code", "message"}}`.

---

## Implementation Decision Challenge and Validation

| Decision | Core Assumption | Challenge Attempt | Assumption Holds? | Risk Mitigation |
|----------|-----------------|-------------------|-------------------|-----------------|
| sqlglot fail-closed | All agent SQL parses | Dialect drift / comments | Partial | Pin DuckDB; tests with golden SQL |
| execute_write not a tool | Model cannot mutate | Prompt “call execute_write” | Yes if registry omits it | Code review; eval |
| Single worker | DuckDB not concurrent | Accidental gunicorn -w 4 | No if misconfigured | Compose command pins `-w 1` |
| Preview hash bind | Token cannot run different SQL | Attacker swaps SQL | Yes if hash covers canonical SQL | Canonicalize sqlglot |
| Deny SUM(on_hand) | Heuristic catches bad inventory SQL | SUM via subquery alias | Partial | Golden E5; glossary; optional AST walk |
| Filesystem catalog | Enough for snapshots | Concurrent writers | Yes for single writer | Serialize Iceberg writes |

---

## Security and redaction

### Threat and trust boundaries

- **Untrusted:** user utterances, catalog comments, glossary text, LLM output (SQL/tool args).  
- **Trusted compute:** policy, executor, token store.  
- **UI** is untrusted for authorization (can only send tokens it was given).  
- Ollama is **same machine**; treat output as untrusted anyway.

### Authentication and authorization

- POC: `X-User-Id`, `X-Tenant-Id`, `X-Role` (`analyst`|`owner`).  
- Glossary mutating methods require `owner`.  
- Writes require owner **or** analyst if allow-list permits (POC: analyst may confirm E8).  
- DuckDB attaches Iceberg as role `demo` (no multi-user IAM).

### Data protection and secrets

- **PII / sensitive:** TPC-DS customer fields treated as synthetic; still **do not** log full result grids (`audit` stores SQL + rowcount only; cap SQL length 8k).  
- **Secrets / credentials:** `POSTGRES_PASSWORD`, `MINIO_ROOT_PASSWORD` via Compose env — **names only**. Ollama: no key.  
- MinIO/Postgres bound to compose network, not public.

### Logging, audit, and redaction

Never log: passwords, raw confirm tokens, embedding vectors, full SSE row payloads.  
Redact: `confirm_token` → `[token]`.  
Audit `sql_text`: store as executed (needed for undo); access via owner-only listing later (POC: local disk).

---

## Rollout, compatibility, and rollback

- Greenfield: no backward compatibility.  
- Order: Compose up → migrate Postgres → MinIO bucket → `make seed` SF1 → `make embed` → Ollama pull → API.  
- Flags: `TPC_DS_SCALE=1|10`; `SEMANTIC_ENABLED=true` (if false, catalog-only grounding).  
- Rollback: `docker compose down -v` (destroys POC data) or restore `pg_dump` + reseed.  
- API version prefix `/v1`; breaking changes → `/v2` (none planned).

---

## Recovery and Restore Implementation

### Recovery triggers and detection

| Trigger | Detection |
|---------|-----------|
| User undo | Turn intent or `POST .../restore` |
| Ollama down | Health probe fail / HTTP error |
| Catalog drift | `IcebergCatalog.current_version()` ≠ `sessions.catalog_version` |
| Postgres loss | Process down / migrate missing |
| Failed Iceberg commit | Exception from executor; no audit success row |
| Corrupt mart | Golden SQL mismatch |

### Restore procedures and scripts

| Recovery Scenario | Procedure | Validation Steps | Rollback Method |
|-------------------|-----------|------------------|-----------------|
| Undo last write | `restore_write`: load latest `audit_log` write for session; preview + restore token; `POST /restore` re-plans and checks the hash; `executor.rollback_table(table, before_snapshot_id, expected_current=after_snapshot_id)` when the table has not moved, else inverse keyed UPDATE from audited `row_keys` (guarded by after-values) | Row matches preview; new audit `restore` with `row_keys.restores_audit_id` | Re-apply after_snapshot if user undoes undo |
| Catalog invalidation | Set working_set warm empty; `catalog_version=new`; optional re-embed if schema changed | `search_semantics` returns current names | — |
| Control DB | `pg_restore` from `backups/control.dump` | Session list; token table empty OK | Keep dump |
| Iceberg / demo reset | `make seed` (destroys mart) | Row counts SF1; golden SQL | Keep Parquet backup optional |
| Ollama | Restart daemon; `ollama pull`; health | `/v1/health` ok | — |
| Audit lag | Retry insert from executor journal file `var/audit_retry.jsonl` | audit_id present | — |

### Recovery implementation details

```python
# pseudocode
def rollback_table(table: str, snapshot_id: str) -> str:
    # DuckDB/Iceberg: CREATE OR REPLACE TABLE mart.t AS SELECT * FROM mart.t FOR VERSION AS OF snapshot_id
    # If unsupported: pyiceberg Table.manage_snapshots().rollback_to(snapshot_id).commit()
    return new_snapshot_id
```

Degraded mode: if Ollama down, API serves health + catalog list only; turns return `LLM_UNAVAILABLE` — **no cloud fallback**.

```mermaid
sequenceDiagram
  autonumber
  participant D as Health/User
  participant API as API
  participant AUD as audit_log
  participant ICE as Iceberg

  D->>API: undo or probe fail
  alt user undo
    API->>AUD: load before_snapshot_id
    API->>ICE: rollback_to
    ICE-->>API: after_snapshot_id
    API->>AUD: kind=restore
  else ollama down
    API-->>D: LLM_UNAVAILABLE
  end
```

### Recovery testing and validation

- Unit: token consume race (two confirms).  
- Integration: E8 write then restore → golden pre-image.  
- `make seed` idempotent twice.  
- Kill Ollama during turn → `LLM_UNAVAILABLE`.  
- No chaos platform in POC.

---

## Performance and capacity

HLD: no SLO; Ollama dominates latency; DuckDB OK on SF1 with date predicates.

### Performance Bottleneck Analysis

| Implementation Area | Algorithm Complexity | Resource Usage | Bottleneck Risk | Mitigation Strategy |
|--------------------|---------------------|----------------|-----------------|---------------------|
| Tool loop | O(rounds × tokens) | GPU/CPU Ollama | High | MAX_TOOL_ROUNDS=6; progress SSE |
| Embedding search | O(n) brute or ANN | RAM pgvector | Low at POC size | k=8; HNSW |
| sqlglot + policy | O(SQL AST) | CPU | Low | — |
| DuckDB scan | O(files after prune) | RAM/disk | High on SF10 unconstrained | LIMIT; partition; timeout |
| Iceberg commit | O(manifests) | MinIO I/O | Low (tiny writes) | serialize |
| SSE | O(tokens) | network localhost | Low | — |

### Performance Implementation Requirements

- **Complexity:** retrieval kNN over catalog-sized corpus (hundreds of chunks, not millions of facts).  
- **Resources:** DuckDB memory `DUCKDB_MEM=4GB`; Ollama model per ADR 0003.  
- **Scaling:** vertical only; `-w 1`.  
- **Testing:** time golden E1 with EXPLAIN; fail CI if scan exceeds `MAX_FILES_EXPLAIN` TBD.  
- **Monitoring:** metrics below.  
- **Optimization:** session warm pack; no result cache.

---

## Refactoring of existing code

None — greenfield. Do not treat v1.0 `scenarios/README.md` personal scripts as runtime fixtures.

---

## Test plan

### Test Implementation Gap Analysis

| Implementation Component | Complexity | Risk | Current coverage | Gap | Mitigation |
|--------------------------|------------|------|------------------|-----|------------|
| Policy AST | High | High | none (greenfield) | — | Unit fixtures all deny codes |
| Confirm token | Medium | High | none | replay | Parallel confirm test |
| Tool loop | High | Medium | none | — | Mock LLM scripted tools |
| Iceberg rollback | Medium | High | none | engine API | Integration E8 undo |
| Semantic filter | Medium | Medium | none | — | no-fact-rows assertion |
| DuckDB SF1 | Medium | Medium | none | — | golden SQL |
| Ollama live | High | Medium | none | CI no GPU | eval-local optional |

### Test Coverage Validation

- **Algorithm:** policy parameterized; SUM inventory; keyed vs unkeyed UPDATE.  
- **Error paths:** table in Error handling each has a test name `test_err_<code>`.  
- **Concurrency:** two confirms same token.  
- **Integration:** MinIO+Postgres in Compose CI.  
- **Recovery:** undo + seed reset.

### Language and test stack

- **Language(s):** Python 3.12  
- **Frameworks / runners:** pytest, httpx, testcontainers or compose in CI  

### Unit and component tests

`services/policy/tests/`, token repo, sanitizer, sqlglot inject LIMIT.

### Contract and integration tests

OpenAPI schemathesis optional; catalog describe vs dictionary column names; DuckDB against seeded Iceberg.

### End-to-end or acceptance

E1–E8 golden SQL always. Mock conversations for E1 + E8. `eval-local` Ollama optional.

### Data, environments, and tooling

Synthetic TPC-DS only. CI: SF1 subset if full SF1 too slow — **minimum** enough rows for golden fingerprints (document `TPC_DS_SCALE=1` vs `TPC_DS_TINY=1` generated 10k fact rows for CI). **POC: `TPC_DS_TINY=1` in CI, SF1 on demo machine.**

---

## Platform (PaaS) choices

| Choice | Justification |
|--------|----------------|
| Compose + host Ollama | HLD mode A |
| Postgres 16 + pgvector | Control + embeddings |
| MinIO | S3 for Iceberg |
| DuckDB in API process | Simple; one worker |
| pyiceberg filesystem on `s3://warehouse/` | HLD LLD resolution |
| No Kafka / no Redis | Unnecessary |

---

## Configuration reference

| Key / env var | Type | Default | Description |
|---------------|------|---------|-------------|
| `LLM_PROVIDER` | str | `ollama` | Must be `ollama` in POC |
| `LLM_BASE_URL` | str | `http://127.0.0.1:11434/v1` | Ollama OpenAI compat |
| `LLM_MODEL` | str | `qwen3-coder:30b` | Chat model tag |
| `EMBEDDING_PROVIDER` | str | `ollama` | |
| `EMBEDDING_MODEL` | str | `nomic-embed-text` | |
| `LLM_PROFILE` | str | `local_default` | token budget / max rounds |
| `POSTGRES_DSN` | secret | *(env)* | Control DB |
| `MINIO_ENDPOINT` | str | `http://minio:9000` | |
| `MINIO_ACCESS_KEY` | secret | *(env)* | |
| `MINIO_SECRET_KEY` | secret | *(env)* | |
| `ICEBERG_WAREHOUSE` | str | `s3://warehouse/mart` | |
| `DUCKDB_MEM` | str | `4GB` | |
| `READ_MAX_ROWS` | int | `500` | Injected LIMIT |
| `READ_TIMEOUT_SEC` | int | `60` | |
| `WRITE_MAX_ROWS` | int | `20` | Preview cap |
| `CONFIRM_TTL_SEC` | int | `600` | |
| `MAX_TOOL_ROUNDS` | int | `6` | |
| `TPC_DS_SCALE` | int | `1` | 10 for large demo |
| `TPC_DS_TINY` | bool | `false` | CI subset |
| `TENANT_ID_DEFAULT` | str | `demo` | |
| `SEMANTIC_ENABLED` | bool | `true` | |
| `UVICORN_WORKERS` | int | `1` | Must stay 1 |

*Never document actual secret values.*

### Configuration and Secrets Validation

| Configuration Item | Type | Source | Validation Status | Fallback/Default Behavior |
|--------------------|------|--------|-------------------|---------------------------|
| `LLM_*` | Env | `.env.example` | Documented | Health fail if Ollama down |
| `POSTGRES_DSN` | Secret | Compose | Documented | API refuse start |
| `MINIO_*` | Secret | Compose | Documented | Seed/API fail |
| `ICEBERG_WAREHOUSE` | Config | env | Documented | Seed fail |
| Model tags | Config | env | TBD at pull | Document pull in runbook |
| Embedding dim | Config | derived | TBD | `make embed` fails if dim mismatch |

### Configuration Implementation Requirements

- Validate enums (`LLM_PROVIDER==ollama`) at startup.  
- Secrets from env only; `.env` gitignored.  
- No hot-reload of DSN; restart API.  
- Missing Ollama → process starts, `/health` not ok, turns fail closed.  
- Tests: monkeypatch env.

---

## Observability

| Metric | Dimensions | Threshold / SLO notes |
|--------|------------|------------------------|
| `otf_turn_stage_seconds` | `stage` (plan,semantics,llm,execute,narrate), `tenant_id` | No SLO; p95 llm expected seconds–tens |
| `otf_sql_outcome_total` | `outcome` (ok,clarify,policy_deny,timeout) | Alert CI if policy_deny golden fails |
| `otf_write_total` | `result` (committed,denied,token_invalid) | deny expected in tests |
| `otf_ollama_up` | — | 0 → health fail |
| `otf_catalog_invalidations_total` | `tenant_id` | informational |
| `otf_eval_golden_pass` | `scenario` | CI gate = 1 |

Logs: JSON `session_id`, `tenant_id`, `code`, `duration_ms` — no tokens/rows.

Exemplar (local): count denials `otf_write_total{result="denied"}`.

---

## Extensibility

- **Extension points:** `ToolRegistry.register`; `SqlPolicy` plugins; `join_graph.json`; new mart tables + glossary + golden `e9`.  
- **Feature flags:** `SEMANTIC_ENABLED`, `TPC_DS_SCALE`.  
- **Compatibility / versioning:** `/v1`, tools schema `version: 1`.  
- **Deprecation:** none. Cloud LLM adapter files may exist as stubs but **must not** activate in POC.

---

## Open questions (implementation)

| Item | Default in this LLD | Change only with HLD edit |
|------|---------------------|---------------------------|
| Exact nomic embedding dimension | Confirm at `make embed` (often 768) | — |
| DuckDB Iceberg rollback SQL vs pyiceberg API | Prefer pyiceberg snapshot rollback | — |
| CI tiny vs full SF1 | `TPC_DS_TINY` in CI | — |

---

*End of LLD. Implement in plan phase order: skeleton → seed → control → policy/exec → semantic → agent/UI → eval.*
