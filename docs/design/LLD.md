# Low-Level Design — otf-agentic-sql

**Status:** Final — describes the code as built (v1.1)  
**HLD:** [HLD.md](HLD.md) · **Plan:** [plan.md](../plan.md) · **Evaluation:** [evaluation.md](../evaluation.md)

### Revision history

| Date | Summary |
|------|---------|
| 2026-09-03 | First LLD: modules, REST/SSE/tool contracts, control schema, policy, recovery |
| 2026-11-01 | Write hardening: dry-run pre-image hash, bound tokens (`purpose`, `audit_id`), `restore_write`, `propose_sql {intent, sql?}`, `propose_write {intent, promo_id?, action?, owner?}` |
| 2026-11-04 | Region slot, glossary fragment validation, bulk-write denial, metrics, doctor, demo reset |
| 2026-11-08 | Final: prompt context (schema + sample values + glossary), `propose_sql` template fallback, `LLM_REASONING_EFFORT`, eval harnesses (`eval-local`, `eval-suite`) |

---

## 1. Module map

| Package | Files | Responsibility |
|---------|-------|----------------|
| `apps/chat/` | `templates/index.html`, `static/chat.css` | Single-page chat: SSE turn stream, result tables, clarify, preview + confirm/restore dialog, working-set panel |
| `services/control_api/` | `main.py` | FastAPI app: `/v1` routes, SSE, confirm/restore, glossary, health, metrics |
| `services/agent/` | `loop.py` | Tool loop, system prompt, history replay, working set, SSE events |
| `services/agent/tools/` | `registry.py` | Tool schemas and handlers (`propose_sql` template, `propose_write` resolution, `restore_write`) |
| `services/agent/llm/` | `adapter.py`, `mock_script.py` | `OllamaAdapter` (OpenAI-compatible HTTP), scripted `MockLlm` for the merge gate |
| `services/semantic/` | `index.py`, `embed.py`, `sanitize.py` | Embed glossary + catalog cards into pgvector; search; sanitizer |
| `services/catalog/` | `iceberg_catalog.py` | pyiceberg catalog: list/describe tables, snapshots, schema hash (`current_version`) |
| `services/policy/` | `sql_policy.py`, `write_policy.py`, `limits.py` | Read policy, write plan + allow-list, limits |
| `services/execution/` | `duckdb_mart.py`, `duckdb_exec.py`, `restore.py` | Locked-down DuckDB over Iceberg; read/explain; dry run + write; rollback / inverse restore |
| `services/control_store/` | `db.py`, `repo.py`, `tokens.py`, `audit.py`, `migrate.py`, `seed_control.py`, `migrations/*.sql` | Postgres access, tokens, audit, migrations, glossary/allow-list seed |
| `services/observability/` | `metrics.py` | In-process counters/histograms, Prometheus text, `otf.events` log |
| `warehouse/` | `seed.py`, `tiny_mart.py`, `sf1_scale_mart.py`, `tpcds_mart.py`, `demo_reset.py`, `sql/mart.sql`, `seed_data/*.json` | Mart generation and load into Iceberg on MinIO |
| `eval/` | `golden/*.sql`, `fingerprint.py`, `conversations.py`, `test_*.py`, `run_eval_mock.py`, `run_eval_local.py`, `suite100.py`, `run_suite_local.py` | Golden SQL, E1–E8 / N1–N8 suites, live harnesses |
| `scripts/` | `doctor.py`, `query_mart.py` | Environment check; manual golden-SQL runner |
| `contracts/` | `openapi.yaml`, `tools.schema.json` | HTTP and tool contracts |
| `deploy/` | `compose.yaml` | Postgres + pgvector, MinIO, bucket init |

```mermaid
classDiagram
  class ControlAPI { POST_sessions() POST_turns_SSE() POST_confirm() POST_restore() GET_health() GET_metrics() }
  class AgentLoop { run_turn(session, text) }
  class Adapter { complete(messages, tools) }
  class ToolRegistry { dispatch(name, args, ctx) }
  class SqlPolicy { check_read(sql) }
  class WritePolicy { plan_write(sql) }
  class DuckdbExec { execute_read() explain() dry_run_write() apply_write_plan() }
  class Restore { plan_restore() apply_restore() }
  class SemanticIndex { search_semantics() rebuild() }
  class IcebergCatalog { list_tables() describe_table() current_version() }
  ControlAPI --> AgentLoop
  AgentLoop --> Adapter
  AgentLoop --> ToolRegistry
  ToolRegistry --> SqlPolicy
  ToolRegistry --> SemanticIndex
  ToolRegistry --> IcebergCatalog
  ToolRegistry --> DuckdbExec
  ControlAPI --> WritePolicy
  ControlAPI --> Restore
  WritePolicy --> DuckdbExec
```

**Interaction style:** synchronous HTTP + SSE. Everything after the API is in-process function calls on one worker (`UVICORN_WORKERS=1`). Turns in one session are serial (session row lock). No message bus.

## 2. External API (`/v1`)

Identity headers: `X-User-Id`, `X-Tenant-Id`, `X-Role` (`analyst` | `owner`); defaults `analyst` / `demo`. Errors: `{"detail": {"code", "message"}}`; 400 validation, 403 policy/binding, 409 token/conflict, 503 dependencies, 500 unexpected (no stack trace).

| Operation | Method / path | Request | Response | Notes |
|-----------|---------------|---------|----------|-------|
| Chat page | `GET /` | — | HTML | |
| Health | `GET /v1/health` | — | `{ok, ollama, postgres, minio, llm_provider, llm_model}` | `ok=false` if Ollama is down (mock mode skips it) |
| Metrics | `GET /v1/metrics` | — | Prometheus text | §10 |
| Create session | `POST /v1/sessions` | `{tenant_id?, user_id?}` | `{session_id}` | |
| Working set | `GET /v1/sessions/{id}/working-set` | — | `{tables[], slots{}, assumptions[], …}` | |
| Turn | `POST /v1/sessions/{id}/turns` | `{text}` | `text/event-stream` | Events below |
| Confirm write | `POST /v1/sessions/{id}/confirm` | `{confirm_token}` | `{status, rowcount, before_snapshot_id, after_snapshot_id, audit_id, row_keys}` | Single-use; bound to session + tenant + `purpose=write` |
| Undo | `POST /v1/sessions/{id}/restore` | `{confirm_token, audit_id?}` | as confirm + `mode` (`rollback` \| `inverse`), `status: restored` | Token required (`TOKEN_REQUIRED`); `purpose=restore` |
| Glossary list | `GET /v1/glossary/terms` | — | `{terms[]}` | |
| Glossary upsert | `PUT /v1/glossary/terms/{term_id}` | term body | `{term_id}` | `X-Role: owner`; `sql_fragment` validated (`GLOSSARY_INVALID`) |

**SSE events:** `progress {stage, round?, name?}` (`plan`, `catalog_invalidated`, `llm`, `tool`) · `text {delta}` · `clarify {questions[]}` · `preview {kind, nl, sql, table, rowcount, confirm_token, preview_rows, columns, mode?, audit_id?}` (`kind` = `write` → UI posts `/confirm`; `restore` → `/restore`) · `result {columns, rows, sql}` · `error {code, message}` · `done {}`.

## 3. Tools (model → system)

Schemas: `services/agent/tools/registry.py` (mirrored in `contracts/tools.schema.json`).

| Tool | Args | Returns |
|------|------|---------|
| `list_tables` | `{namespace?}` | `{tables:[{name, description}]}` |
| `describe_table` | `{table}` | `{columns, partitions, snapshot_id}` |
| `search_semantics` | `{query, k?}` | `{hits:[{kind, ref, text, score}]}` |
| `propose_sql` | `{intent, sql?}` | `{sql, notes[], slots, assumptions[]}` or `{clarify}` or error — **never executes** (§6.3) |
| `explain_sql` | `{sql}` | `{plan_text}` |
| `execute_read` | `{sql}` | `{columns, rows, sql}` — read policy first, audited |
| `propose_write` | `{intent, promo_id?, action?, owner?}` | `{kind: write, preview_rows, sql, nl, confirm_token, table, rowcount}` or `{clarify}` (§6.4) |
| `restore_write` | `{audit_id?}` | `{kind: restore, mode, audit_id, preview_rows, sql, confirm_token}` (§6.5) |
| `ask_user` | `{questions:[{id, prompt, choices?}]}` | ends the turn with a `clarify` event |

**Invariant:** there is no `execute_write` tool. A model call to it returns `TOOL_FORBIDDEN`; the only mutation entries are `POST /confirm` and `POST /restore`.

## 4. Data model

### 4.1 Control Postgres

Authoritative DDL: `services/control_store/migrations/001_init.sql`, `002_phase6a.sql`. Every table carries `tenant_id`.

```sql
sessions        (session_id UUID PK, tenant_id, user_id, catalog_version, working_set JSONB, created_at)
messages        (message_id UUID PK, session_id FK, tenant_id, role user|assistant|tool, body JSONB, seq BIGSERIAL, created_at)
audit_log       (audit_id UUID PK, tenant_id, session_id, principal, kind read|write|restore, sql_text, rowcount,
                 duration_ms, before_snapshot_id, after_snapshot_id, table_name, row_keys JSONB,
                 llm_provider, llm_model, created_at)
confirm_tokens  (token_hash PK, tenant_id, session_id, preview_hash, sql_text, purpose write|restore,
                 audit_id, expires_at, consumed_at)
glossary_terms  (term_id PK, tenant_id, term, definition, sql_fragment, tables TEXT[], updated_at)
write_allow_list(tenant_id, table_name, column_name, allowed_values JSONB, PK(tenant_id, table_name, column_name))
semantic_chunks (chunk_id UUID PK, tenant_id, kind catalog|glossary, ref, body, embedding VECTOR(768), catalog_version)
```

- Raw confirm token: 32-byte URL-safe secret, HMAC'd with `CONFIRM_HMAC_SECRET`; only the hash is stored; the client sees the raw token once in the `preview` event.
- Message bodies: assistant `{text, tool_calls[]}`, tool `{tool_call_id, name, content}`; tokens are stored as `[token]`.
- `audit_log.row_keys` for writes: `{key_column, rows:[{key, before, after}]}`; restores add `restores_audit_id`.

### 4.2 Iceberg mart

Namespace `mart`, columns in the [column dictionary](../data/column-dictionary.md), view definitions in `warehouse/sql/mart.sql`.

| Table | Key columns |
|-------|-------------|
| `fact_store_sales` | `sale_date`, `store_id`, `item_id`, `customer_id` (−1 anonymous), `promo_id` (0 none), `quantity`, `net_paid`, `cost`, `ext_sales`, `channel` |
| `fact_store_returns` | `return_date`, `store_id`, `item_id`, `ticket_ref`, `return_amt`, `return_qty` |
| `fact_inventory` | `inv_date`, `warehouse_id`, `item_id`, `on_hand_qty` (semi-additive) |
| `dim_date` | `date_key`, `cal_date`, `fiscal_year`, `fiscal_quarter`, `fiscal_week`, `iso_week` |
| `dim_store` | `store_id`, `store_name`, `region`, `open_date`, `close_date` |
| `dim_item` | `item_id`, `item_name`, `category`, `brand`, `class` |
| `dim_customer` | `customer_id`, `segment` |
| `dim_promotion` | `promo_id`, `promo_name`, `status`, `owner`, `start_date`, `end_date`, `mechanic` |
| `dim_warehouse` | `warehouse_id`, `region` |

Seeds: `make seed` (TINY, ~800 rows) and `make seed-sf1` (SF1-scale, ~5.3M rows; TPC-DS `dsdgen` via the DuckDB extension if present, else `sf1_scale_mart.py`). The seeded scale is recorded in `warehouse/.seed_state/scale.txt` and selects the golden fingerprints.

### 4.3 Glossary seed

`warehouse/seed_data/glossary.json` (13 terms). The ones the scenarios depend on:

| term_id | Definition used by the agent |
|---------|------------------------------|
| `margin` | `(SUM(net_paid) - SUM(cost)) / NULLIF(SUM(net_paid), 0)` (`sql_fragment`) |
| `sales` | Sales / revenue = `SUM(net_paid)`, not `ext_sales` |
| `same_store` | Stores open before both period starts and not closed before both ends |
| `promo_lift` / `no_promotion` | Promotion vs baseline lines (`promo_id = 0`), same grain, no fan-out |
| `return_rate` | `SUM(return_amt) / SUM(net_paid)` per store over the same window |
| `trailing_window` | Last N days ending at an explicit as-of date |
| `weeks_of_supply` | `AVG(on_hand_qty)` at one `inv_date` ÷ average weekly units; never `SUM(on_hand_qty)` |
| `new_customer` / `anonymous_customer` | First purchase ever inside the period; exclude `customer_id = -1` |
| `fiscal_period` | `dim_date.fiscal_year` + `fiscal_quarter`; clarify fiscal vs calendar |
| `markdown` | `dim_promotion.mechanic = 'markdown'` |

### 4.4 Invariants

- No distributed transaction between Postgres and Iceberg: audit rows are written only after the Iceberg commit succeeds.
- A confirm token is usable iff `consumed_at IS NULL AND expires_at > now()` and session, tenant, purpose (and audit for restore) match.
- `write_allow_list` is the only write surface; status transition `draft` → `approved` only.
- `semantic_chunks.embedding` dimension matches `EMBEDDING_MODEL`; `make doctor` checks it.

## 5. Concurrency

- One API worker; DuckDB connections are per call and locked down.
- Per session: `SELECT … FOR UPDATE` on `sessions` for a turn or confirm.
- Token consume is one atomic `UPDATE … WHERE token_hash=$1 AND consumed_at IS NULL AND expires_at > now() RETURNING *`.
- A process-wide `WRITE_LOCK` serializes Iceberg overwrite and rollback; two concurrent confirms produce one commit and one `STALE_PREVIEW`.

## 6. Algorithms

### 6.1 Read policy (`sql_policy.py`)

1. Parse with sqlglot (DuckDB dialect); failure → `SQL_PARSE_ERROR` (fail closed).
2. Exactly one statement; `SELECT`/`WITH`/`EXPLAIN` only. `INSERT`, `DELETE`, `DROP`, `ALTER`, `CREATE`, `TRUNCATE`, `COPY`, `ATTACH`, `DETACH`, `PRAGMA`, set operations such as `UNION` → `DDL_OR_FORBIDDEN`. `UPDATE` → `WRITE_REQUIRES_CONFIRM`.
3. Table sources must be `mart.*` tables in the catalog.
4. Any `SUM` whose argument resolves (through CTEs and aliases) to `fact_inventory.on_hand_qty` → `SEMI_ADDITIVE_SUM`.
5. Top-level `LIMIT` kept only as an integer literal ≤ `READ_MAX_ROWS`, otherwise replaced; missing → injected.
6. Execution on a DuckDB connection with external access and extension autoload disabled, registering only the referenced mart tables; `READ_TIMEOUT_SEC` interrupt → `EXEC_TIMEOUT`.

### 6.2 Write policy (`write_policy.py`, `duckdb_exec.py`)

A write is allowed only if all hold:

- Statement is `UPDATE mart.dim_promotion`; `SET` columns ⊆ allow-list; `status` may only become `approved`.
- `WHERE` is an AND-only conjunction with exactly one top-level `promo_id = <int literal>`, plus `status = 'draft'` for approvals; no `OR`, `NOT`, subqueries or `UPDATE … FROM`.
- Dry run on the current snapshot: `COUNT(*)` and the ordered pre-image under that `WHERE`; count in `1..WRITE_MAX_ROWS` (else `WRITE_DENIED`).
- `preview_hash = sha256(canonical SQL + "\n" + sha256(pre-image JSON))`.
- At confirm: token consumed with binding checks; dry run repeated on the exact snapshot being overwritten; hash mismatch → `STALE_PREVIEW`; 0 rows or applied ≠ dry count → `WRITE_CONFLICT`. Never reports `committed` without rows.
- "Approve all …" without a promotion → `BULK_WRITE_DENIED`.

### 6.3 `propose_sql` routing

```
asked = user message + "\n" + intent
if sql given:
    read policy + qualify against live catalog  → {sql, notes} or SQL_VALIDATE_ERROR / policy error
elif beyond_template(asked):                     # §6.3.1
    UNSUPPORTED_INTENT "the template covers margin or sales by one grouping in one quarter;
                        this question needs <reason>: write the SELECT yourself and pass it as `sql`"
    (+ "the user named no year or date — if the answer depends on a period or as-of date,
        call ask_user for it first" when no explicit period is present)
else:
    slots = session slots ⊕ parse_slots(intent) ⊕ parse_slots(user message)
    year without quarter → UNSUPPORTED_INTENT ("names a whole year: write the SELECT yourself")
    missing period / unknown region → clarify (fiscal|calendar, year, quarter; dim_store regions)
    else → template SQL (metric from glossary sql_fragment or SUM(net_paid);
           group by category|class|brand|region|store; fiscal/calendar year + quarter;
           optional region filter; same-store restriction) → qualify → {sql, slots, assumptions}
```

#### 6.3.1 `beyond_template` reasons

| Reason | Triggers (word-boundary regexes) |
|--------|----------------------------------|
| ranking | top/bottom N, highest, lowest, most, least, best, worst, rank |
| comparison | % change, change, growth, vs/versus, compare, YoY, side by side, difference, share |
| other measure | units, quantity, how many, number of, count, distinct, average, cost, discount, net sales |
| time grain | monthly/weekly/daily, month/week/day, each/by/per (fiscal) year or quarter, ISO dates, month names |
| other subject | channel, web/online, customer, segment, promotion, markdown, holiday, inventory, on-hand, supply, warehouse, items/SKUs, opened, return phrases |
| an item filter | any category or brand value from `dim_item` (two `SELECT DISTINCT` reads; `UNION` is denied by policy) |

"Explicit period" = a 4-digit year 19xx/20xx, "each/every/all/per (fiscal) year/quarter", "in the data", or "all-time". "store region" is normalized to the region grouping before slot parsing.

### 6.4 `propose_write` resolution

Promotion resolved in order: explicit `promo_id > 0` (≤ 0 treated as absent) → unique exact name → "promo N" in the text → token overlap with `promo_name`; ties → `clarify` listing candidates; unknown id → `UNKNOWN_PROMO`. `action` = approve (from `draft` only; non-draft → no token) or set owner. Output: preview rows, plain-language change, keyed `UPDATE`, token (`purpose=write`).

### 6.5 Undo (`restore.py`)

`restore_write {audit_id?}` loads the session's latest write audit (non-UUID `audit_id` = latest). Mode `rollback` if the table's current snapshot equals the audit `after_snapshot_id`, else `inverse` (keyed `UPDATE` back to the audited before-values, guarded by the after-values so later writes survive). Preview + token (`purpose=restore`, bound to the audit). `POST /restore` re-plans, compares `restore_preview_hash(mode, audit_id, write_hash)` and applies; a second undo → `NOTHING_TO_RESTORE`.

### 6.6 Tool loop (`loop.py`)

```
progress(plan); load session; if catalog schema hash changed: reset working set, progress(catalog_invalidated)
record user message; messages = [system prompt, replay(history in seq order)]
for round in 1..MAX_TOOL_ROUNDS:
    progress(llm, round)
    resp = adapter.complete(messages, tools)        # any adapter error → error LLM_UNAVAILABLE, done
    if resp.tool_calls:
        for call: progress(tool, name); result = dispatch(call, ctx{tenant, session, principal, working_set, user_text})
                  append tool message; update working set
                  clarify → emit clarify, done
                  write/restore token → emit preview
                  execute_read rows → emit result
        continue
    emit text; done
error MAX_ROUNDS
```

`MAX_TOOL_ROUNDS` defaults to 6 (enough for the scripted mock); live runs use 10. There is no in-loop retry: an Ollama "error parsing tool call" (HTTP 500) ends the turn as `LLM_UNAVAILABLE`.

### 6.7 System prompt context

Built once per turn and identical across rounds (keeps Ollama's prefix cache warm):

1. Fixed instructions: apply glossary definitions exactly; never invent columns or values; one `ask_user` when a period, as-of date or promotion is missing; `propose_sql` then `execute_read`; omit `sql` only for one-quarter margin/sales by one grouping; never `SUM(on_hand_qty)`; writes via `propose_write`, undo via `restore_write`; never claim a write happened.
2. Every mart table with its columns; low-cardinality string columns (≤ 12 distinct values, cached per catalog version) carry their values in brackets. Columns matching `name|email|phone|address|birth|ssn` are never sampled; values are sanitized and truncated to 40 characters.
3. The owner glossary, sanitized: all terms while there are ≤ `GLOSSARY_INLINE_MAX` (30), else the glossary hits of `search_semantics(user message, k=8)`.

### 6.8 Semantic index

`make embed` sanitizes and embeds glossary terms and one card per mart table (name, columns, description) with `nomic-embed-text` into `semantic_chunks`, tagged with the catalog schema hash. Search: cosine distance (`<=>`) filtered by tenant, boosted for tables in the session working set. In mock mode, a lexical search over the same chunks replaces embeddings (no Ollama call). The index never holds fact rows (`assert_no_fact_payloads`).

### 6.9 LLM adapter

`OllamaAdapter.complete` posts `{model, messages, tools, stream: false}` to `LLM_BASE_URL/chat/completions` with `LLM_TIMEOUT_SEC`; adds `reasoning_effort` only when `LLM_REASONING_EFFORT` is set (reasoning models such as `gpt-oss`). Tool-call arguments that are not valid JSON become `{}`. `get_adapter()` returns `MockLlm` when `MOCK_LLM=1` or `LLM_PROVIDER=mock`, else requires `LLM_PROVIDER=ollama`. `MockLlm` scripts E1–E8, refinements, refusals and negative paths from the conversation (`mock_script.py`); it is the only runtime code allowed to read golden SQL.

## 7. Error codes

| Code | Where | HTTP / surface | Meaning |
|------|-------|----------------|---------|
| `LLM_UNAVAILABLE` | loop | SSE error | Ollama unreachable, timed out or returned an error (including unparseable tool calls) |
| `MAX_ROUNDS` | loop | SSE error | Tool loop limit reached |
| `TOOL_FORBIDDEN` / `UNKNOWN_TOOL` / `TOOL_ERROR` | registry | tool result | Forbidden tool, unknown tool, handler exception |
| `SQL_PARSE_ERROR` / `SQL_VALIDATE_ERROR` | policy / qualify | tool result | Unparseable SQL; unknown table or column |
| `DDL_OR_FORBIDDEN` | read policy | tool result | Non-SELECT statement, set operation, non-mart source |
| `WRITE_REQUIRES_CONFIRM` | read policy | tool result | `UPDATE` sent to the read path |
| `SEMI_ADDITIVE_SUM` | read policy | tool result | `SUM(on_hand_qty)` |
| `EXEC_TIMEOUT` | executor | tool result | Read exceeded `READ_TIMEOUT_SEC` |
| `UNSUPPORTED_INTENT` | `propose_sql` | tool result | Template cannot express the ask; write the SQL |
| `UNKNOWN_PROMO` / `BULK_WRITE_DENIED` / `WRITE_DENIED` | write path | tool result / 403 | Unknown promotion; "approve all"; policy or row-count violation |
| `TOKEN_REQUIRED` | confirm/restore | 400 | No token |
| `TOKEN_BINDING` | confirm/restore | 403 | Token from another session, tenant, purpose or audit (stays usable) |
| `TOKEN_INVALID` / `TOKEN_REUSED` | confirm/restore | 409 | Expired/unknown; already consumed |
| `STALE_PREVIEW` / `WRITE_CONFLICT` | confirm | 409 | Rows changed since preview; 0 or different row count |
| `NOTHING_TO_RESTORE` / `RESTORE_DENIED` | restore | 409 / tool result | Already restored; restore not allowed |
| `WRITE_FAIL` | confirm | 500 | Iceberg commit failed (no audit row) |
| `GLOSSARY_INVALID` | glossary PUT | 400 | `sql_fragment` not one unqualified scalar expression |
| `NOT_FOUND` | API / loop | 404 / SSE | Unknown session |

## 8. Security and redaction

- Untrusted: user text, LLM output (SQL, tool arguments), glossary and catalog text. Trusted: policy, executor, token store.
- Never logged: passwords, raw confirm tokens (`[token]`), embedding vectors, result rows. Audit SQL capped at 8k characters.
- Secrets only from the environment; `.env` is git-ignored; `.env.example` holds development defaults marked `_change_me`.
- Postgres, MinIO and the API bind to `127.0.0.1` by default (`API_HOST` overrides for a trusted network).
- Sanitizer patterns: `ignore previous`, `system:`, `you are now`, `<|…|>` → `[filtered]`.

## 9. Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `LLM_PROVIDER` | `ollama` | `ollama` or `mock` |
| `LLM_BASE_URL` | `http://127.0.0.1:11434/v1` | Ollama OpenAI-compatible endpoint |
| `LLM_MODEL` | `qwen3-coder:30b` | Chat model (alternative `gpt-oss:20b`) |
| `LLM_REASONING_EFFORT` | unset | `low` \| `medium` \| `high`, reasoning models only |
| `LLM_TIMEOUT_SEC` | `180` | Per completion; use 600 for live CPU runs |
| `MOCK_LLM` | unset | `1` selects `MockLlm` |
| `EMBEDDING_MODEL` | `nomic-embed-text` | 768-d |
| `GLOSSARY_INLINE_MAX` | `30` | Inline whole glossary up to this many terms |
| `MAX_TOOL_ROUNDS` | `6` | Use 10 with a live model |
| `POSTGRES_DSN` | env | Control database |
| `MINIO_ENDPOINT`, `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY` | env | Object store |
| `ICEBERG_WAREHOUSE` | `s3://warehouse/mart` | Warehouse root |
| `READ_MAX_ROWS` / `READ_TIMEOUT_SEC` | `500` / `60` | Read limits |
| `WRITE_MAX_ROWS` | `20` | Dry-run cap |
| `CONFIRM_TTL_SEC` / `CONFIRM_HMAC_SECRET` | `600` / env | Token lifetime and HMAC key |
| `TENANT_ID_DEFAULT` | `demo` | Default tenant |
| `API_HOST` / `API_PORT` | `127.0.0.1` / `8088` | API bind |
| `UVICORN_WORKERS` | `1` | Must stay 1 |
| `TPC_DS_TINY` / `TPC_DS_SCALE` | `false` / `1` | Seed scale |

Ollama itself needs `OLLAMA_CONTEXT_LENGTH=16384`: the 4096 default silently truncates the tool prompt (see [llm-local.md](../runbooks/llm-local.md)).

## 10. Observability

| Metric | Labels |
|--------|--------|
| `otf_turn_stage_seconds` | `stage` (`plan`, `llm`, `narrate`, `semantics`, `execute`, `tool`), `tenant_id` |
| `otf_sql_outcome_total` | `outcome` (`ok`, `clarify`, `policy_deny`, `timeout`, `error`) |
| `otf_write_total` | `kind` (`write`, `restore`), `result` (`committed`, `denied`, …) |
| `otf_ollama_up` | — |
| `otf_catalog_invalidations_total` | `tenant_id` |

Plus one JSON `otf.events` log line per turn (session, tenant, outcome, duration).

## 11. Test and evaluation design

| Layer | Files | Notes |
|-------|-------|-------|
| Smoke / contracts | `tests/test_smoke.py` | Required files, env keys, compose |
| Catalog + executor | `tests/test_catalog.py`, `tests/test_policy_exec.py` | Allow/deny matrix, LIMIT cap, timeout, write plan, snapshots |
| Control store | `tests/test_control_store.py` | Sessions, single-use tokens, binding |
| Semantic | `tests/test_semantic.py` | Glossary hits, sanitizer, no fact rows, version busting |
| API + agent (mock) | `tests/test_api_mock.py`, `tests/test_phase6a.py`, `tests/test_phase6b.py`, `tests/test_agent_context.py` | Write/undo matrix, template routing, region slot, prompt context |
| Golden SQL | `eval/test_golden.py`, `eval/fingerprint.py` | Per-scale fingerprints (row count + checksum of sorted rows) |
| Conversations | `eval/test_conversations.py` (E1–E8), `eval/test_negatives.py` (N1–N8), `eval/test_demo_script.py` | Scripted multi-turn, fingerprinted |
| S100 harness | `tests/test_suite100.py` | Suite shape, value matching |

210 tests in total; the merge gate (`make test`, `make eval-mock`, `make golden-check`, `make lint`) runs with Ollama stopped. `tests/conftest.py` resets promotions 17 and 11 after write tests; mock tests and a live eval must not run concurrently (both touch `dim_promotion`).

**Live harnesses**

- `make eval-local` (`eval/run_eval_local.py`): E1–E8 conversations on Ollama. Per scenario: clarify asked, results, golden fingerprints, **final answer** (golden metric values found in the model's last answer; ≥ 90% = ✓), `search_semantics` used, policy outcome, seconds per turn, strict pass. Writes `eval/reports/eval-local-<stamp>.{md,json}` with model and reasoning effort.
- `make eval-suite` (`eval/run_suite_local.py`, cases in `eval/suite100.py`): 100 single-turn questions. Result cases pass when ≥ 90% of golden metric values appear in the returned rows and the result has ≤ 2n + 2 rows; values match within 0.5% relative, after rounding to 2–4 decimals, or as percent ×100. Refuse cases pass with no result and no preview; preview cases need the marker (`promo_id = 17`) in the preview SQL; clarify cases need a clarify and no result. Resumable per case (`eval/reports/suite100-<model>[-<effort>][-<tag>].jsonl` + `.md`); `--only`, `--groups`, `--fresh`, `--tag`, `--compare`. Each row records the tools called, tool errors, the final SQL, pass/fail and a miss reason:

  - `asked to clarify`;
  - `wrong values`;
  - `too many rows`;
  - `no result`;
  - `model SQL fails on re-run`;
  - `answered without asking`;
  - `turn failed (<code>)`;
  - `no preview`.

  `--compare` reclassifies `asked to clarify` without an `ask_user` call as `template clarify`: `propose_sql` asked instead of the model. It then tabulates groups, timings and miss reasons side by side. A template hand-back (`UNSUPPORTED_INTENT`) counts as a tool error even though it is the intended path. The results and their analysis are in [evaluation.md](../evaluation.md).

## 12. Extensibility

- New mart tables: add to `mart.sql`, glossary terms, golden SQL and fingerprints; the prompt picks up columns and sample values from the catalog automatically.
- New write: add allow-list rows and a write-plan rule; the token/preview/undo path is generic over keyed single-table updates.
- New engine or catalog: `duckdb_mart` / `iceberg_catalog` are the only engine and catalog touch points.
- New model: any Ollama tag via `LLM_MODEL`; a remote OpenAI-compatible URL works through `LLM_BASE_URL` but `get_adapter` currently requires `LLM_PROVIDER=ollama`.
