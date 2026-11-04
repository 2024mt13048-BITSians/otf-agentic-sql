# Changelog

## v1.0 — 2026-08-19 (FROZEN design baseline)

Frozen scope: product direction, scenario eval suite, and the outline deck. This baseline is the reference for review and estimation; new ideas go to the v1.1 backlog below rather than editing v1.0 in place.

### Included

- `README.md` — thesis, locked product decisions, OTF mental model, four-plane architecture, RAG boundary, read vs controlled-write protocol, agent skills, integration method, corner cases, MVP path.
- `scenarios/README.md` — eval suite S1–S7.
  - Personal lake: S1 subscriptions, S2 leave vs hike, S4 cash runway, S6 travel energy.
  - Enterprise analytics: **S3 retail merchandising** (star schema, SCD2, semi-additive inventory, fiscal calendar), **S5 retail banking portfolio** (semi-additive balances, as-of FX, delinquency roll rates, IFRS 9), **S7 warehouse operations** (freshness SLA, data quality, lineage, expiring waiver write).
- `decisions/0001-product-direction.md` — tenancy, mutability, latency, glossary ownership.
- `decisions/0002-freeze-v1.md` — the freeze itself.
- `slides/index.html` — 7-slide browser deck covering the full outline, including S3 and S7 in depth.

### Locked decisions

| Decision | Choice |
|----------|--------|
| Tenancy | Personal lake first; SaaS seams (`tenant_id`) designed in, not built |
| Mutability | Read-heavy; writes require preview, explicit confirm, owner allow-list, keyed predicate |
| Latency | Not an SLO for v1; DuckDB / Spark SQL acceptable |
| Glossary | Data owner curates metrics and synonyms; agent never invents definitions |
| Format | Iceberg only in v1 |

### Deliberately not in v1.0

- Any implementation code, connectors, or dataset
- Delta / Hudi support, multi-tenant isolation, interactive engines (Trino / StarRocks)
- Approved HLD / LLD (`generated-docs/` not written yet)

### Post-freeze engineering pack (2026-08-19) — not a product-scope change

HLD input, still Draft/Proposed:

- `architecture.md` — components, contracts, recovery, UI, target code anchors
- `sdlc-context/plans/otf-agentic-sql/` — `plan.md`, `requirements-scorecard.md`, `HLD-READY.md`
- `decisions/0003-v1-engineering-defaults.md` — Proposed MinIO, DuckDB, hard UPDATE, demo allow-list

### Post-freeze — manager POC alignment (2026-09-03)

Manager feedback applied; POC proceeds on enterprise retail + Ollama (no Jira).

- `scenarios/enterprise-retail-e1-e8.md` — **primary** eval (full turn scripts E1–E8)
- `scenarios/README.md` — S1–S7 marked archive / demoted
- `decisions/0003`, `0004` — **Accepted**
- Scorecard BB-12 / BB-26–33 → E1–E8; BB-13–19 demoted
- `generated-docs/hld/.../HLD.md`, `generated-docs/lld/.../LLD.md` — Draft designs
- `architecture.md`, `data-strategy.md`, `plan.md` — aligned to E1–E8

### Phase 0 scaffold (2026-09-03)

Repo skeleton for implementation (no agent/API yet):

- Package layout under `apps/`, `services/`, `warehouse/`, `eval/`, `contracts/`
- `deploy/compose.yaml` — Postgres 16 + pgvector, MinIO (+ bucket init); images via `quay.io/minio/*`
- `.env.example`, `Makefile`, `pyproject.toml`, `tests/test_smoke.py`, `.github/workflows/ci.yml`
- `docs/runbooks/llm-local.md` — host Ollama pull / URL notes

### Phase 1 warehouse + catalog (2026-09-22)

- TINY Iceberg mart on MinIO (`make seed` / `TPC_DS_TINY=1`) sized for E1–E8
- `services/catalog/iceberg_catalog.py` + `services/execution/duckdb_mart.py`
- `eval/golden/e1.sql`…`e8.sql`; golden + catalog tests green (no LLM)
- Glossary + write-allow-list JSON sidecars under `warehouse/seed_data/`

### Phase 2 control plane (2026-09-22)

- `services/control_store/migrations/001_init.sql` — sessions, messages, audit, confirm_tokens, glossary, allow_list, semantic_chunks (pgvector)
- Repos + HMAC confirm tokens (single-use); audit writers
- `make migrate` / `make seed-control`; `tests/test_control_store.py` green

### Phase 3 policy + execution (2026-09-22)

- `services/policy/` sqlglot gates + write allow-list
- `services/execution/duckdb_exec.py` read/write/rollback with Iceberg snapshots
- `scripts/query_mart.py` + `docs/runbooks/query-mart.md` for manual E1–E8 SQL
- `tests/test_policy_exec.py` green

### Phase 4–5 agent stack (2026-09-22)

- Semantic index: Ollama `nomic-embed-text` → pgvector `semantic_chunks` (`make embed`)
- Agent tool loop + Ollama/mock adapter; `execute_write` not model-callable
- FastAPI `/v1` SSE turns, confirm, restore, health; HTMX chat at `/`
- `make eval-mock` (E1 + E8) green; `make api` to serve UI

### Phase 6a honesty (2026-11-01)

Closes the LLD contract gaps found on 2026-10-21 (spec: `spec-phase-6a-honesty.md`).

- Writes: dry-run `COUNT(*)` + ordered pre-image at propose and again at commit on the same snapshot scan; `preview_hash = sha256(SQL + pre-image hash)`; `STALE_PREVIEW` / `WRITE_CONFLICT` (409) instead of committing 0 or different rows; audit `row_keys` carries before/after values
- Confirm tokens bound to session + tenant + purpose (`write`|`restore`) + audit (`002_phase6a.sql`); mismatch → 403 `TOKEN_BINDING`, token stays usable
- `propose_write {intent, promo_id?, action?, owner?}` resolves the promo from the utterance (ambiguous → clarify; non-draft → no token); no more fixed promo 17
- Undo: `restore_write` tool → restore preview + token → `POST /restore` (token required); snapshot rollback only when the table has not moved, else an inverse keyed UPDATE that keeps later writes
- Session state: tool calls/results persisted (tokens redacted) and replayed in order; working set filled (tables, slots, assumptions, clarify answers); `catalog_version` from a schema hash, change resets the working set
- Reads audited (`kind=read`, provider/model); user `LIMIT` capped at `READ_MAX_ROWS`
- `propose_sql {intent, sql?}`: glossary-template slot filling (margin `sql_fragment` added to the glossary) or model SQL, both qualified against the live catalog; golden SQL only inside `MockLlm`
- Chat UI: restore previews confirm via `/restore`, undo hint, working set refreshed each turn
- Tests: `tests/test_phase6a.py`, binding tests in `tests/test_control_store.py`, promo reset fixture in `tests/conftest.py`; `make eval-mock` now includes Phase 6a

### Phase 6b eval + demo readiness (2026-11-04)

- SF1 generator decorrelated (`_mix` hash instead of `i % n` chains): every golden scenario now has a real answer — E1 is Books on both scales, E3 has new customers, E5 has three regions, E6 opens five stores in 2001; about 10% of sales lines carry no promotion. SF1 reseeded, `eval/golden/expected/sf1.json` regenerated; dsdgen seeds are labelled `sf<N>-dsdgen`
- 6a leftovers closed: reads register only the mart tables the SQL references (`mart_tables` + `connect_mart(only=…)`); a process write lock serializes Iceberg overwrite and rollback (two concurrent confirms → one commit, one `STALE_PREVIEW`); semantic chunks carry the live catalog schema hash instead of `"v1"`
- `propose_sql`: region filter from the utterance (`East`/`West`, unknown or vague region → clarify listing `dim_store` regions); "same but …" follow-ups reuse the prior slots with refinement notes
- Policy: glossary `sql_fragment` must be one unqualified scalar expression (no tables, subqueries, aliases, `*`, or `SUM(on_hand_qty)`) — checked at glossary PUT (400 `GLOSSARY_INVALID`, stored normalized) and again at use; "approve all …" writes without a promo → `BULK_WRITE_DENIED`
- Mock LLM scripts E2–E7 from the conversation (`services/agent/llm/mock_script.py`), plus why-semi-additive, show-SQL, DDL, PII and naive-SUM paths; out-of-domain questions get a refusal
- Eval: `eval/test_conversations.py` (E1–E8 multi-turn, fingerprinted), `eval/test_negatives.py` (N1–N8), `eval/test_demo_script.py` (replays the demo runbook); `make eval-local` runs the same conversations on Ollama and writes a matrix to `eval/reports/`
- Ops: `make doctor`, `make demo-reset` (roll `dim_promotion` back to the seed snapshot), `GET /v1/metrics` (turn stage seconds, SQL outcomes, writes, Ollama up, catalog invalidations) and one JSON `otf.events` log line per turn
- Live Ollama (`make eval-local`): E1 and E8 strict pass; E2–E7 run model-written, policy-checked SQL but miss the golden fingerprints (model skips glossary definitions or simplifies the question). Fixes from that run: system prompt lists every mart table's columns; live `MAX_TOOL_ROUNDS=10`; `propose_write` ignores placeholder `promo_id ≤ 0`; `restore_write` treats a non-UUID `audit_id` as the session's latest write
- Docs: `docs/runbooks/demo-script.md` (new), `llm-local.md` (`OLLAMA_CONTEXT_LENGTH=16384` is required — the 4096 default silently truncates the tool prompt), `query-mart.md` expectations refreshed; tests in `tests/test_phase6b.py`

### v1.1 backlog (carried from open decisions)

1. How long Iceberg-only before Delta / Hudi via catalog abstraction or UniForm/XTable. *(v1 implementation: Iceberg-only; proposed in ADR 0003)*
2. Which columns are write-allow-listed in the demo dataset. *(proposed table in architecture.md §9)*
3. Soft-delete versus hard `UPDATE` for “not interested” style state changes. *(proposed: hard UPDATE, ADR 0003)*
4. Local object store (MinIO) versus cloud bucket for the personal lake. *(proposed: MinIO, ADR 0003)*
5. Whether S5 (banking) stays read-only or gains an allow-listed analyst annotation column. *(proposed: stays read-only)*
