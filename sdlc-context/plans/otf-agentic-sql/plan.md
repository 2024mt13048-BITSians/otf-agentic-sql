# Plan — otf-agentic-sql (implementation)

**Feature slug:** `otf-agentic-sql`  
**Status:** ✅ **Closed 2026-11-04** — Phases 0–5 landed (2026-09-22); re-verified 2026-10-21: merge gate red, LLD gaps tracked in Phases 5.9 / 6a / 6b; 5.9 done 2026-10-21; 6a done 2026-11-01; **6b done 2026-11-04** (see "Done when" at the end)  
**Working name:** Enterprise retail conversational SQL POC  
**Authority:** [`LLD.md`](../../../generated-docs/lld/otf-agentic-sql/LLD.md) for contracts; this plan for **order**

## Specs / design

| Artifact | Path | Status |
|----------|------|--------|
| HLD | `generated-docs/hld/otf-agentic-sql/HLD.md` | Draft |
| LLD | `generated-docs/lld/otf-agentic-sql/LLD.md` | Draft |
| POC scenarios | `scenarios/enterprise-retail-e1-e8.md` | **Active** |
| Archive scenarios | `scenarios/README.md` (S1–S7) | Demoted |
| Data strategy | `sdlc-context/plans/otf-agentic-sql/data-strategy.md` | Accepted |
| LLM + automation | `sdlc-context/plans/otf-agentic-sql/llm-and-automation.md` | Draft |
| ADRs | `decisions/0001`–`0004` | **0001–0004 Accepted** |

**Rule:** Plan drives task order. LLD drives technical contracts. If they conflict, stop and align docs — do not invent a third behavior.

---

## Status snapshot (verified 2026-10-21)

Phases 0–5 landed 2026-09-22; Phase 6 not started. A re-verification against the code on 2026-10-21 found the merge gate **red** and several Phase 2–5 items that are scaffolded rather than done to LLD contract. Ticked boxes below are kept as history; `⚠` notes record what the re-check found and which new phase fixes it.

| Gate | Result 2026-10-21 | Cause | Fixed in |
|------|-------------------|-------|----------|
| `make test` | ~~3 failed~~ → **green** (Ollama stopped) | E1 golden asserted TINY answer on SF1 seed; mock E1 needed Ollama | 5.9 ✅ |
| `make eval-mock` | ~~failed~~ → **green** | `search_semantics` called Ollama embeddings in mock mode | 5.9 ✅ |
| `make eval-local` | ~~stub (`exit 1`)~~ → **implemented**, matrix in `eval/reports/` | Phase 6 not started | 6b ✅ |
| Runtime | ~~Ollama not reachable~~ → `make doctor` checks it (needs `OLLAMA_CONTEXT_LENGTH=16384`) | host daemon down | 6b ✅ |

---

## How to work each phase

1. Open the phase checklist below.  
2. Implement only that phase’s files (from LLD component inventory).  
3. Run the phase **Verification** before starting the next.  
4. Tick `[ ]` → `[x]` only when the phase **Verification** ran green on the **current seed** — a scaffold or hard-coded stand-in is not done.  
5. Prefer `make test` (no LLM) as the merge gate; `make eval-local` is optional. The merge gate must pass with Ollama **stopped**.

---

## Phase 0 — Skeleton + Compose

Design docs already exist. This phase creates the empty repo layout and local deps.

- [x] HLD drafted  
- [x] LLD drafted  
- [x] Create packages: `apps/chat/`, `services/{control_api,agent,semantic,catalog,policy,execution,control_store}/`, `warehouse/`, `eval/`, `contracts/`, `deploy/`  
- [x] `deploy/compose.yaml`: Postgres 16 + pgvector, MinIO; `UVICORN_WORKERS=1` later on API  
- [x] `.env.example` with LLD config keys (no secrets committed)  
- [x] `Makefile`: `lint`, `test`, `compose-up`, `compose-config`, `seed`, `embed`, `eval-mock`, `eval-local`  
- [x] Empty pytest + CI smoke; `docker compose config` OK  
- [x] Install host **Ollama**; `qwen3-coder:30b` + `nomic-embed-text` pulled (`make ollama-check` OK)  
- [x] Docker group membership (user can run `docker ps`)  
- [x] `docs/runbooks/llm-local.md` (host URL / `host.docker.internal`)

**Verification:** `compose config` passes; `make test` green; models pulled. Runtime: `ollama serve` + `make compose-up` (Postgres + MinIO via quay.io) are up.

**Next:** Phase 2 — Control plane (Phase 1 complete).

---

## Phase 1 — Warehouse + catalog (no agent yet)

- [x] Manager accept retail + TPC-DS + E1–E8 scripts (`scenarios/enterprise-retail-e1-e8.md`)  
- [x] `warehouse/sql/mart.sql` + `docs/column-dictionary.md` (business names)  
- [x] `warehouse/seed.py`: TINY Iceberg on MinIO (`TPC_DS_TINY=1`); `make seed-sf1` tries TPC-DS dsdgen (`tpcds_mart.py`), else falls back to the **synthetic SF1-scale generator** `sf1_scale_mart.py` (~2.88M sales, ~288k returns, 2M inventory capped) — *not* to TINY  
- [x] Glossary seed rows (`warehouse/seed_data/glossary.json`)  
- [x] `write_allow_list` seed (`warehouse/seed_data/write_allow_list.json`)  
- [x] `services/catalog/`: `list_tables`, `describe_table`, snapshots  
- [x] `eval/golden/e1.sql` … `e8.sql` (+ `e8_preview.sql`)  
- [x] `make seed` idempotent; golden SQL runs on DuckDB via pyiceberg Arrow (**no LLM**)

> ⚠ 2026-10-21: golden assertions are **TINY-coupled** — `test_e1_books_worst_margin` and `test_executor_golden_e1` fail on the SF1-scale seed. SF1 data comes from a synthetic generator, not real dsdgen. → 5.9

**Verification:** Fact tables populated; dictionary matches describe; all eight goldens pass; catalog contract test green.

**Next:** Phase 2 — Control plane.

---

## Phase 2 — Control plane

- [x] `migrations/001_init.sql` (sessions, messages, audit_log, confirm_tokens, glossary, allow_list, semantic_chunks)  
- [x] `services/control_store/` repos + confirm token HMAC/hash (single-use, TTL, preview_hash)  
- [x] Audit writers for read/write/restore  
- [x] Session CRUD via repo tests (`tests/test_control_store.py`)  
- [x] `make migrate` + `make seed-control` (glossary + allow-list from warehouse sidecars)

> ⚠ 2026-10-21: `consume_confirm_token` does not check `session_id`/tenant, and `/confirm` never compares the token's session to the path session (WB-CTL-03 "bound to session" unmet). `preview_hash` is a hard-coded string, not a hash of SQL + pre-image. → 6a

**Verification:** Session round-trip; token reuse → `TokenConflictError` (409); every table has `tenant_id`; migrate applied.

**Next:** Phase 3 — Policy + DuckDB execution.

---

## Phase 3 — Policy + DuckDB execution

- [x] `services/execution/duckdb_exec.py`: read / explain / write / rollback_table  
- [x] `services/policy/`: sqlglot fail-closed; LIMIT inject; deny DDL/unbounded; deny `SUM(on_hand_qty)`; write allow-list + keyed `promo_id`  
- [x] Snapshot ids on successful write → returned (audit wiring in API Phase 5)  
- [x] Deny/allow pytest suite (`tests/test_policy_exec.py`)  
- [x] Query CLI + runbook: `scripts/query_mart.py`, `docs/runbooks/query-mart.md`

> ⚠ 2026-10-21: write policy matches `WHERE` by **regex** — `promo_id = 17 OR status = 'draft'` passes the key check (would approve every draft); no `WRITE_MAX_ROWS` check; `UPDATE … FROM` not inspected. `SUM(on_hand_qty)` ban is regex (bypass via CTE alias / `SUM(on_hand_qty*1)`; over-blocks valid SUM across warehouses at one `inv_date`). `READ_TIMEOUT_SEC` not enforced. Reads never audited (BB-10). → 6a
>
> ✅ 2026-10-21 (step-3 hardening): write policy, semi-additive ban and read table sources now decided on the sqlglot AST; executor applies exactly the parsed plan; `READ_TIMEOUT_SEC` enforced (`EXEC_TIMEOUT`); DuckDB read connection locked down (no external access / extension autoload). Still open: read audit, LIMIT cap, write concurrency — see `_bmad-output/implementation-artifacts/deferred-work.md` in the Ccode workspace.

**Verification:** Unbounded UPDATE denied; E8-shaped UPDATE commits with snapshots + rollback; goldens pass through executor.

**Next:** Phase 4 — Semantic / RAG.

---

## Phase 4 — Semantic / RAG

- [x] `services/semantic/`: sanitize → embed (Ollama) → `semantic_chunks`  
- [x] `search_semantics` + warm-table boost; catalog version on chunks  
- [x] `make embed` after seed  
- [x] Tests: glossary hit for `margin`; index contains **no** fact-row payloads  

> ⚠ 2026-10-21: sessions are created with `catalog_version="v1"` (hard-coded), so catalog-version invalidation (BB-23) never fires. Sanitizer is 4 regexes (BB-22 thin). → 6a

**Verification:** Search returns glossary/catalog hits.

---

## Phase 5 — Agent + Control API + Chat UI

- [x] `services/agent/llm/`: Ollama adapter + `MOCK_LLM` for CI  
- [x] Hand-rolled tool loop; **`execute_write` not a model tool**  
- [x] Tools: list/describe/search/propose_sql/explain/execute_read/propose_write/ask_user  
- [x] FastAPI `/v1`: sessions, turns (SSE), confirm, working-set, glossary, health, restore  
- [x] Chat UI: thread, progress, working set, confirm modal  
- [x] Mock LLM fixtures for E1 read + E8 confirm (`make eval-mock`)

> ⚠ 2026-10-21 — scaffolded, not to LLD contract:
> - Mock E1 **fails without Ollama** (`search_semantics` → `embed_one`). → 5.9
> - `propose_sql` is a keyword router returning `eval/golden/e1.sql` / `e2.sql` (else a generic `dim_item` count); the model never writes SQL and WB-AG-03 schema validation is not exercised. → 6a
> - `propose_write` ignores intent — always `e8.sql` (`promo_id=17`). → 6a
> - Mock-E1 special case lives inside runtime `services/agent/loop.py`. → 5.9
> - Tool-call messages are not replayed from history (multi-turn refinements lose prior SQL); `update_working_set` is never called (BB-20 panel always empty). → 6a
> - `/restore` rolls back with **no preview / confirm token** and rolls the whole table to `before_snapshot_id` (clobbers later writes). → 6a
> - `eval/test_conversations.py` is empty; `eval-mock` = `test_api_mock` + one policy test. → 6b

**Verification:** Mock E1+E8 pass; `/health` ok with mock; UI uses API only.

**Next:** Phase 5.9 — Get green.

**Run UI:** `make api` → open http://127.0.0.1:8088/ (set `MOCK_LLM=1` for scripted demos without waiting on the 30B model).

---

## Phase 5.9 — Get green (merge gate without Ollama) — ✅ done 2026-10-21

Small, mechanical: restore a trustworthy gate before changing behavior.

- [x] Mock-mode semantic search (keyword search over the owner glossary) in `services/semantic/` when `MOCK_LLM=1` / `LLM_PROVIDER=mock` — no Ollama call on the mock path  
- [x] Move the mock-E1 shortcut out of `services/agent/loop.py` into the mock adapter (`MockLlm` scripts search → propose_sql → execute_read → narrate)  
- [x] Scale-aware goldens: per-scale expected fingerprints (`eval/golden/expected/{tiny,sf1}.json`: row count + checksum of sorted rows); tests read `warehouse/.seed_state/scale.txt`; `make golden-fingerprints` / `make golden-check`  
- [x] Assert result fingerprint, not hard-coded TINY values (`Books`)

**Verification:** with Ollama **stopped**, `make test` and `make eval-mock` are green on the SF1-scale seed (TINY fingerprints generated from the same generator, not yet checked against a live TINY seed).

**Next:** Phase 6a — Honesty.

---

## Phase 6a — Honesty (close LLD contract gaps) — ✅ done 2026-11-01

Safety spine first, then session state, then generation.

- [x] **Write policy on AST** (`services/policy/write_policy.py`): `WHERE` is an AND-only conjunction with exactly one top-level `promo_id = <int literal>`; deny `OR`/`NOT`/subqueries/`UPDATE … FROM`; status guard must be a top-level `status = 'draft'` conjunct *(done 2026-10-21)*  
- [x] **Dry-run count:** `SELECT COUNT(*)` with the same `WHERE` at propose and at confirm; must equal preview rowcount and be `<= WRITE_MAX_ROWS`; rowcount 0 at commit → conflict, not `committed`  
- [x] **Token binding** (`services/control_store/repo.py`, `/confirm`): consume only when `session_id` + `tenant_id` match the path session; `preview_hash = sha256(canonical sqlglot SQL + pre-image row hash)`, recomputed at confirm  
- [x] **`propose_write` from intent:** resolve `promo_id` from the utterance (ask if ambiguous) instead of always `e8.sql`  
- [x] **Restore via confirm:** `restore_write` tool → preview + token → `POST /restore` consumes token; snapshot rollback only if the table's current snapshot == audit `after_snapshot_id`, else inverse keyed UPDATE with preview  
- [x] **Session state:** replay tool-call/tool-result messages from history; call `update_working_set` (tables from describe/execute, assumptions from `ask_user` answers); set `catalog_version` from the catalog and invalidate on change (BB-23)  
- [x] **Read audit + limits:** `audit kind=read` on every `execute_read` with provider/model (BB-10, WB-LLM-04); ~~enforce `READ_TIMEOUT_SEC` via DuckDB interrupt~~ *(timeout done 2026-10-21)*; cap user `LIMIT` at `READ_MAX_ROWS`  
- [x] **Semi-additive check on AST:** resolve `SUM` arguments through CTEs/aliases (sqlglot); POC keeps "deny any SUM of `on_hand_qty`" *(done 2026-10-21)*  
- [x] **`propose_sql` real path:** LLM (or glossary-template slot filling) → sqlglot qualify against live catalog schema (WB-AG-03); golden-file routing only inside the mock adapter

> ✅ 2026-11-01 notes (spec `Ccode/_bmad-output/implementation-artifacts/spec-phase-6a-honesty.md`):
> - **Write path:** `duckdb_exec.dry_run_write` counts + reads the ordered pre-image under the plan's `WHERE` (built from `WritePlan.filters`) on a single-table locked-down DuckDB (`duckdb_mart.connect_table`). `preview_hash = sha256(plan.sql + "\n" + sha256(pre-image JSON))`. `apply_write_plan` re-runs the dry run on the exact snapshot scan it overwrites: 0 rows / applied ≠ dry → `WRITE_CONFLICT`, hash mismatch → `STALE_PREVIEW` (both 409), over `WRITE_MAX_ROWS` → `WRITE_DENIED`. Audit `row_keys` = `{key_column, rows[{key, before, after}]}`.
> - **Tokens:** migration `002_phase6a.sql` adds `confirm_tokens.purpose` (`write`|`restore`) + `audit_id`, and `messages.seq`. `consume_confirm_token(…, session_id, tenant_id, purpose[, audit_id])` consumes only on a full match; a mismatch raises `TokenBindingError` (403) and leaves the token usable.
> - **`propose_write {intent, promo_id?, action?, owner?}`:** explicit id → unique exact name → `promo N` → token overlap; ties → `clarify` with candidates. Approve only from `draft`; set owner. No golden file.
> - **Restore:** `restore_write {audit_id?}` (default latest write in the session) previews and issues a `purpose=restore` token; `POST /restore` requires it (`TOKEN_REQUIRED` 400). Snapshot rollback only if the table's current snapshot == audit `after_snapshot_id`, else inverse keyed UPDATE (later writes kept). Second undo → `NOTHING_TO_RESTORE`. Logic in `services/execution/restore.py`.
> - **Session state:** tool calls + results persisted (tokens → `[token]`) and replayed in `seq` order; `update_working_set` fills tables (describe/execute), slots + assumptions (`propose_sql`), `{question, answer}` (reply to a pending clarify). `catalog_version = IcebergCatalog.current_version()` (schema-only hash); a change resets the working set.
> - **Reads:** `execute_read` writes `audit kind=read` (principal, provider, model, rowcount, duration, SQL ≤ 8k) on success only; top-level `LIMIT` kept only as an int literal ≤ `READ_MAX_ROWS`, else replaced (`LIMIT NULL` / `ALL` / `%` / huge).
> - **`propose_sql {intent, sql?}`:** glossary-template slot filling (margin from glossary `sql_fragment`, or sales; group by category|class|brand|region|store; fiscal or calendar year+quarter; merged over session slots; missing period → clarify) or model SQL; both policy-checked and qualified with sqlglot `validate_qualify_columns` against the live catalog (`SQL_VALIDATE_ERROR`); anything else → `UNSUPPORTED_INTENT`. Golden SQL is read only by `MockLlm` (same-store → `e2.sql` as `sql`).
> - Tests: `tests/test_phase6a.py` (every spec matrix row + E8 approve → undo → pre-image, template E1 fingerprint, working set, read audit), `tests/test_control_store.py` (binding), `tests/conftest.py` resets promos 17/11 in `finally`. Verified on the SF1 seed with Ollama stopped: `make test`, `make eval-mock`, `make golden-check` green.
> - ~~Still open (not 6a): write concurrency queue, lazy `connect_mart`, dsdgen `scale.txt` marker (deferred); semantic chunks still tagged `catalog_version="v1"` at embed time.~~ → all closed in 6b (2026-11-04), see below.

**Verification:** new deny tests — `promo_id = 17 OR …`, cross-session token, stale pre-image, restore without token, SUM via CTE alias; E1 multi-turn refinement keeps prior filters; working-set API returns tables + assumptions after E1; audit has `read` rows.

**Next:** ~~Phase 6b — Demo.~~ Done 2026-11-04.

---

## Phase 6b — Eval + demo readiness

- [x] Full E1–E8 mock conversations in `eval/test_conversations.py` (scripted tool calls per turn)  
- [x] Negative suite N1–N8: out-of-domain, "approve all drafts", DDL ask, cross-tenant session, semi-additive trap, PII ask, glossary injection, ambiguous region  
- [x] `make eval-local` (live Ollama): per-scenario matrix — clarify asked, SQL valid, result fingerprint match, glossary used, policy outcome, seconds/turn  
- [x] Undo/restore E2E: E8 approve → undo → pre-image matches  
- [x] `make demo-reset`: roll back `dim_promotion` to seed snapshot (fast; full `make seed` remains the hard reset)  
- [x] `make doctor`: Ollama reachable + tags pulled, embedding dim, MinIO bucket, migrations, seed scale, goldens  
- [x] Metrics hooks from LLD Observability section (minimal)  
- [x] Manager demo script (SF1 + Ollama): E1 clarify → result, E5 semi-additive guard, E8 preview → confirm → undo

**Verification:** `make doctor` green; `make eval-local` matrix recorded; undo restores pre-image; demo script rehearsed on the demo machine.

> **Done 2026-11-04 — notes**
> - **SF1 data defect found and fixed first.** The SF1-scale generator chained `i % n` expressions, so item, store, customer, date and promo were correlated: E3 had no new customers, E5 one region, E6 no new stores, and E1 picked an artefact (Sports). `warehouse/sf1_scale_mart.py` now hashes each column independently (`_mix`), opens stores 10/20/30/40/50 on 2001-06-01, adds late customers, and gives Books a 1.35× cost; about 10% of lines carry no promotion. Reseeded; `eval/golden/expected/sf1.json` regenerated; E1 is Books on both scales. dsdgen seeds are labelled `sf<N>-dsdgen`.
> - **6a leftovers:** `connect_mart(only=mart_tables(sql))` loads only referenced tables; `WRITE_LOCK` serializes Iceberg overwrite + rollback (test: two concurrent confirms → one commit, one `STALE_PREVIEW`); semantic chunks tagged with the live catalog schema hash.
> - **Agent:** region slot (`East`/`West`; unknown or vague → clarify with `dim_store` regions), "same but …" refinement reuses prior slots; glossary `sql_fragment` validated as one unqualified scalar expression at PUT and at use (`GLOSSARY_INVALID`); bulk "approve all" → `BULK_WRITE_DENIED`. `MockLlm` scripts E2–E7 in `services/agent/llm/mock_script.py`.
> - **Eval:** `eval/test_conversations.py` (E1–E8), `eval/test_negatives.py` (N1–N8), `eval/test_demo_script.py` (replays `docs/runbooks/demo-script.md`), all in `make eval-mock`. `make eval-local` → `eval/reports/eval-local-*.{md,json}`.
> - **Ops:** `make doctor`, `make demo-reset`, `GET /v1/metrics`, JSON `otf.events` turn log; tests in `tests/test_phase6b.py`.
> - **Live Ollama matrix (qwen3-coder:30b, CPU, `OLLAMA_CONTEXT_LENGTH=16384`):** strict pass on **E1** (clarify → model-written SQL → 2/2 fingerprints, ~195 s/turn; `eval/reports/eval-local-20261104-1555.md`) and **E8** (preview → confirm → undo → pre-image, ~72 s/turn; `eval-local-20261104-1722.md`). E2–E7 return results from model-written SQL that pass policy and catalog validation, but none matches the golden fingerprint (`eval-local-20261104-1619.md`): the model skips glossary definitions (same-store, weeks of supply), picks the wrong column for a value (`class = 'Electronics'` instead of `category`), or answers a simpler question (absolute sales instead of % change). No policy breach in any run — `SUM(on_hand_qty)` never ran.
> - **Defects the live run exposed, fixed:** the tool loop ran out at `MAX_TOOL_ROUNDS=6` in 5/7 scenarios (live default now 10 in `eval-local` and the demo runbook; LLD default 6 kept for mock); the system prompt now carries every mart table's columns (models were guessing `date_id`, `sales_qty`); `propose_write` treats `promo_id ≤ 0` as not given (0 is the "no promotion" row — the model sent it as a placeholder and was told promo 0 is already approved); `restore_write` treats a non-UUID `audit_id` (e.g. `"None"`) as "latest write in this session". Regression tests in `tests/test_phase6a.py`. Re-run after the fixes: E7 2/2 results (was 1/2), E3 1/2 (was 0/2), E8 pass (`eval-local-20261104-1710.md`, `-1722.md`).
> - **Gates (2026-11-04, after the fixes):** `make test` 189 passed (mock), `make eval-mock` OK, `make golden-check` SF1 7/7, `make doctor` 0 failing with Ollama up, `make demo-reset` at seed.
> - **Known limits:** CPU-only inference (~40 prompt tok/s → minutes per turn); owner role is a demo `X-Role` header; metrics are in-process (one API worker); E5 weeks-of-supply follows the glossary literally (region-level average on-hand ÷ weekly units, so values are small); `MockLlm` is scripted, so `eval-mock` proves the plumbing and policy, not model quality.

---

## Candidates after 6b (v1.1 — not committed)

- Live-model quality on E2–E7: retrieve glossary hits server-side and inject them every turn (the model often skips `search_semantics`), add capped sample values to catalog cards (`category` vs `class`), few-shot one golden per scenario; re-run `make eval-local`  
- Glossary-template slot filling as primary SQL path; free-form SQL fallback behind policy  
- OTF-native scenarios: E11 snapshot diff ("what changed since yesterday?"), E12 freshness ("is the mart safe to report on?")  
- Per-turn trace (flight recorder) → replay, permalinks, eval  
- `git init` + `v1.0-freeze` / per-phase tags (ADR 0002 enforceable)  
- Sync drift in `llm-and-automation.md` (S1–S7 gates), `data-strategy.md` (E8 "to live", `dim_channel`), scorecard (undo → BB-33), `HLD-READY.md`

---

## Suggested calendar (solo POC)

| Week | Focus | Status |
|------|--------|--------|
| 1 | Phase 0 + Phase 1 seed/goldens | Done 2026-09-03 → 09-22 |
| 2 | Phase 2 + Phase 3 (policy is the safety spine) | Done 2026-09-22 (gaps → 6a) |
| 3 | Phase 4 + Phase 5 API (mock LLM first) | Done 2026-09-22 (gaps → 5.9 / 6a) |
| 4 | Phase 5.9 + Phase 6a (write policy, tokens, restore, session state) | Done 2026-11-01 |
| 5 | Phase 6b + manager demo | Done 2026-11-04 |

Do **not** start the UI before Phase 3 policy works — otherwise you demo unsafe SQL. Do **not** demo before 6a write-policy items are green — otherwise you demo a bypassable write path.

---

## First commands (Phase 0 kickoff)

```bash
# after skeleton exists
cp .env.example .env          # fill secrets locally only
make compose-up
docker compose -f deploy/compose.yaml config
make test
ollama pull qwen3-coder:30b   # or qwen2.5-coder:7b
ollama pull nomic-embed-text
```

Then Phase 1: `make seed` → run `eval/golden/*.sql`.

---

## Done when

**Status 2026-11-04: met.** E1 and E8 pass strictly on live Ollama (`qwen3-coder:30b`) with agent-generated SQL and a bound confirm/undo; `make test` + `make eval-mock` green with the mock model; see the Phase 6b notes.

You can: open the chat UI → ask an E1-style margin question → get real DuckDB results from Iceberg **with SQL the agent generated (not a golden file)** → (E8) preview → confirm → audit shows snapshot ids → undo (itself preview + confirm) works — all with **Ollama**, no cloud LLM, no Jira — and `make test` + `make eval-mock` are green with Ollama stopped.
