# Implementation plan and status

**Status:** Complete — Phases 0–6b, v1.1 experiments and final evaluation (2026-11-09). Final S100: qwen 70/100, gpt-oss 91/100; merge gate green.  
**Contracts:** [LLD](design/LLD.md) · **Architecture:** [HLD](design/HLD.md) · **Results:** [evaluation.md](evaluation.md)

The plan sets the order of work and the LLD sets the contracts; when they disagreed, the documents were aligned before coding. A phase was ticked only when its verification ran green on the current seed. A scaffold or a hard-coded stand-in did not count.

## Summary

| Phase | Scope | Completed |
|-------|-------|-----------|
| 0 | Repository skeleton, Compose (Postgres + pgvector, MinIO), Makefile, host Ollama | 2026-09-03 |
| 1 | Retail mart on Iceberg (TINY + SF1-scale), catalog, golden SQL E1–E8 | 2026-09-22 |
| 2 | Control plane: migrations, repos, confirm tokens, audit | 2026-09-22 |
| 3 | SQL policy (sqlglot) and DuckDB execution with snapshots | 2026-09-22 |
| 4 | Semantic index (glossary + catalog → pgvector) | 2026-09-22 |
| 5 | Agent loop, tools, Ollama/mock adapter, FastAPI + SSE, chat UI | 2026-09-22 |
| 5.9 | Restore a trustworthy merge gate without Ollama | 2026-10-21 |
| 6a | Close the LLD contract gaps found by review (write path, tokens, undo, session state) | 2026-11-01 |
| 6b | Evaluation suites, live-model matrix, demo readiness | 2026-11-04 |
| v1.1 | Live-model context, model A/B, S100 suite, template fix | 2026-11-08 |
| Final | Final evaluation (gpt-oss with the fix: 91/100) and merge gate | 2026-11-09 |

## Phase 0 — Skeleton

- [x] Packages `apps/chat/`, `services/{control_api,agent,semantic,catalog,policy,execution,control_store}/`, `warehouse/`, `eval/`, `contracts/`, `deploy/`
- [x] `deploy/compose.yaml`: Postgres 16 + pgvector, MinIO + bucket init
- [x] `.env.example` (development defaults only), `Makefile`, `pyproject.toml`, smoke tests
- [x] Host Ollama with `qwen3-coder:30b` and `nomic-embed-text` (`make ollama-check`)

**Verification:** `make compose-config`, `make test` green; models pulled.

## Phase 1 — Warehouse and catalog

- [x] Business-named mart (`warehouse/sql/mart.sql`) and [column dictionary](data/column-dictionary.md)
- [x] `make seed` (TINY, ~800 rows) and `make seed-sf1` (TPC-DS `dsdgen` if available, else the synthetic SF1-scale generator: ~2.9M sales, ~288k returns, 2M inventory rows)
- [x] Glossary and write-allow-list seeds (`warehouse/seed_data/`)
- [x] `services/catalog/`: list, describe, snapshots
- [x] `eval/golden/e1.sql` … `e8.sql` (+ `e8_preview.sql`) running on DuckDB over Iceberg with no LLM

## Phase 2 — Control plane

- [x] `001_init.sql`: sessions, messages, audit log, confirm tokens, glossary, allow-list, semantic chunks
- [x] Repositories; HMAC-hashed single-use confirm tokens with TTL; audit writers
- [x] `make migrate`, `make seed-control`

## Phase 3 — Policy and execution

- [x] `services/policy/`: fail-closed sqlglot parsing, LIMIT injection, DDL denial, semi-additive ban, write allow-list
- [x] `services/execution/`: read, explain, write, rollback with Iceberg snapshot ids
- [x] `scripts/query_mart.py` + [query-mart runbook](runbooks/query-mart.md)

## Phase 4 — Semantic index

- [x] Sanitize → embed (Ollama) → `semantic_chunks`; search with a warm-table boost; `make embed`
- [x] Tests: glossary hit for margin; no fact rows in the index

## Phase 5 — Agent, API, UI

- [x] Ollama adapter + `MockLlm`; hand-rolled tool loop; no write tool for the model
- [x] Tools: list/describe/search, `propose_sql`, `explain_sql`, `execute_read`, `propose_write`, `ask_user`
- [x] FastAPI `/v1`: sessions, SSE turns, confirm, restore, working set, glossary, health
- [x] Chat UI: thread, progress, working set, confirm dialog

## Phase 5.9 — Trustworthy merge gate

A re-verification against the code (2026-10-21) found the merge gate red and several Phase 2–5 items scaffolded rather than done to contract. First step: make the gate honest.

- [x] Mock-mode semantic search (lexical, no Ollama call)
- [x] Mock E1 shortcut moved out of the runtime loop into `MockLlm`
- [x] Per-scale golden fingerprints (`eval/golden/expected/{tiny,sf1}.json`), `make golden-fingerprints`, `make golden-check`

## Phase 6a — Close the contract gaps

Found by the review and fixed:

| Gap | Fix |
|-----|-----|
| Write policy matched `WHERE` with a regex: `promo_id = 17 OR status = 'draft'` passed | AST check: AND-only conjunction, one `promo_id = <literal>`, no `OR`/`NOT`/subqueries/`UPDATE … FROM` |
| `SUM(on_hand_qty)` ban bypassable through a CTE alias | Resolve `SUM` arguments through CTEs and aliases |
| Tokens not bound to the session; `preview_hash` a constant | Tokens bound to session, tenant, purpose (and audit for restore); `preview_hash = sha256(SQL + pre-image)`, re-checked at commit (`STALE_PREVIEW`, `WRITE_CONFLICT`) |
| Undo rolled the whole table back with no confirm | `restore_write` → preview + token → `POST /restore`; rollback only if the table has not moved, else inverse keyed UPDATE |
| `propose_write` always approved promo 17 | Resolve the promotion from the utterance; ambiguous → clarify |
| `propose_sql` returned golden files | Model SQL or glossary-template slot filling, both qualified against the live catalog; golden SQL only inside `MockLlm` |
| Tool calls not replayed; working set always empty; catalog version hard-coded | Ordered replay (tokens redacted), working set filled, schema-hash catalog version |
| Reads not audited; user `LIMIT` uncapped; no read timeout | `kind=read` audit with provider/model; LIMIT cap; `EXEC_TIMEOUT` |

**Verification:** new deny tests (`OR` widening, cross-session token, stale pre-image, restore without token, SUM via CTE alias); E1 refinement keeps prior filters; working set returned after E1; read audit rows.

## Phase 6b — Evaluation and demo readiness

- [x] E1–E8 scripted conversations (`eval/test_conversations.py`) and negatives N1–N8 (`eval/test_negatives.py`): out-of-domain, approve-all, DDL, cross-tenant, semi-additive trap, PII, glossary injection, ambiguous region
- [x] `make eval-local`: live E1–E8 matrix in `eval/reports/`
- [x] Undo end to end: approve → undo → pre-image matches
- [x] `make demo-reset`, `make doctor`, `GET /v1/metrics`, per-turn JSON event log
- [x] [Demo script](runbooks/demo-script.md), replayed by `eval/test_demo_script.py`

Notes:

- **SF1 data defect fixed first.** The generator chained `i % n` expressions, so item, store, customer, date and promotion were correlated (E3 had no new customers, E5 one region). Each key is now hashed independently, and the scenario structure is planted on purpose.
- **Defects the first live run exposed:**
  - the loop ran out at 6 rounds in 5 of 7 scenarios (live runs now use 10);
  - models guessed column names (the prompt now lists every column);
  - `promo_id = 0` sent as a placeholder (now treated as absent);
  - a non-UUID `audit_id` (now means the latest write).
- **Live result then (qwen):** E1 and E8 strict pass. E2–E7 ran valid, policy-checked SQL but missed the golden fingerprints.

## v1.1 — Live-model quality experiments

| Step | Change | Result |
|------|--------|--------|
| Context (2026-11-05) | Whole owner glossary (6 → 13 terms) and low-cardinality sample values in the system prompt; final-answer scoring | Models apply the definitions; E2–E7 still 0/6 for qwen — the gap is SQL composition |
| Model A/B (2026-11-06) | `gpt-oss:20b` (reasoning medium) vs `qwen3-coder:30b` on E1–E8; optional `LLM_REASONING_EFFORT` | gpt-oss 2/7 final answers vs qwen 1/7; gpt-oss 2.7× slower and loses turns to unparseable tool calls |
| S100 suite (2026-11-07) | 100 single-turn questions (`eval/suite100.py`, `make eval-suite`) | qwen 56/100, gpt-oss 84/100; 22 qwen misses caused by the template asking for a period it had been given |
| Template fix (2026-11-08) | `propose_sql` reads the user message; asks beyond the template go back to the model instead of ending the turn | qwen 56 → **70/100**; gpt-oss 84 → **91/100**; template-clarify misses 22 → 0 and 5 → 0 |

## How the v1.1 decisions were made

Each step followed the same loop:

1. measure;
2. classify every miss by reason;
3. list the options;
4. pick the cheapest option that removes the largest class of misses;
5. re-measure.

The full record (failure analysis, options tables, the prediction made before the re-run, and per-case flips) is in [evaluation.md §4–§6](evaluation.md#4-how-the-results-evolved). In short:

1. **First live run.** E2–E7 missed because the model skipped the glossary, guessed column values and simplified questions.
   - Options: a bigger model, server-side context, few-shot examples, extending the template, fairer scoring.
   - Chosen: context and fairer scoring.
   - Rejected: few-shot, because examples close to E1–E8 would leak the answers.
2. **Context experiment.** The model then applied the definitions, but its SQL composition stayed wrong. That pointed at the model, so the next step was a model A/B.
3. **Model A/B.** gpt-oss composed better SQL, but it was slower and lost turns to unparseable tool calls. Eight scenarios could not separate the models reliably, which led to S100.
4. **S100.** Classifying misses by reason exposed the template trap (22 of qwen's 44 misses). Fix 1 (template hand-back) was chosen over Fix 2 (retry an unparseable tool call): it affected 27 cases across both models, against 2 cases for gpt-oss only.
5. **After Fix 1.** qwen gained 14 points (19 fixed, 5 regressed) and gpt-oss gained 7 (12 fixed, 5 regressed). The regressions were run-to-run variation, not the fix. The gap between the models narrowed from 28 to 21 points; what remains is model skill in multi-step SQL.

## Final evaluation

- [x] S100 on `gpt-oss:20b` (medium) with the template fix: **91/100**, 332 s/case (`eval/reports/suite100-gpt-oss-20b-medium-fix1.*`)
- [x] Four-way S100 comparison: `eval/reports/suite100-compare-20261109-0104.md`
- [x] Final merge gate, 2026-11-09 ([evaluation.md §3](evaluation.md#3-final-merge-gate-2026-11-09)):
  - `make lint` OK;
  - `make test` 210 passed;
  - `make eval-mock` 79 passed;
  - `make golden-check` SF1 7/7;
  - `make doctor` 0 failing.
- [ ] Not done: re-run live E1–E8 on the final harness (the 8-hour budget went to S100, which has 12× more cases)

## Future work

- Fix 2: retry once when Ollama cannot parse a tool call (1 of gpt-oss's 9 final S100 misses; 3 turns in E1–E8)
- Sharper glossary wording for near-synonyms (sales vs net sales caused 2 gpt-oss misses); a fixed low sampling temperature so single runs are comparable
- Few-shot examples per question shape; a GPU host for larger models
- OTF-native questions: snapshot diff and table freshness
- Per-turn trace for replay and debugging
- Real authentication, per-tenant isolation, interactive engine adapter (Trino/StarRocks), REST catalog

## Done when

**Met.** In the chat UI, an E1-style margin question gets a clarification, then real DuckDB results from Iceberg with SQL the agent generated. E8 previews a write, commits only after the human confirms, records snapshot ids in the audit log, and undoes it through its own preview and confirm. All of this runs on local Ollama, and `make test` + `make eval-mock` are green with Ollama stopped.
