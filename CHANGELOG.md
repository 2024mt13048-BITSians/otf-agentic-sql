# Changelog

## 1.1.1 — final submission (2026-11-09)

- **Final evaluation.**
  - S100 on `gpt-oss:20b` (medium) with the template fix: **91/100** (332 s/case).
  - Four-way comparison: `eval/reports/suite100-compare-20261109-0104.md`.
  - Per-case flips after the fix:
    - qwen: 19 fixed, 5 regressed;
    - gpt-oss: 12 fixed, 5 regressed.

    None of gpt-oss's regressions went through the changed template path; they are run-to-run variation, since no sampling temperature is fixed. The analysis is in [docs/evaluation.md §5–§6](docs/evaluation.md#5-what-made-it-improve).
- **Final merge gate:**
  - `make lint` OK;
  - `make test` 210 passed;
  - `make eval-mock` 79 passed;
  - `make golden-check` SF1 7/7;
  - `make doctor` 0 failing.

- Documentation consolidated under `docs/`: [HLD](docs/design/HLD.md), [LLD](docs/design/LLD.md), [plan](docs/plan.md), [evaluation](docs/evaluation.md), [ADRs](docs/adr/), [scenarios](docs/scenarios/e1-e8.md), [column dictionary](docs/data/column-dictionary.md), [runbooks](docs/runbooks/). Requirements, data strategy and LLM runtime notes merged into the HLD/LLD; superseded planning notes, the retired personal-lake scenarios, slide decks and interim eval reports removed.
- Security defaults for a public repository: Compose publishes Postgres and MinIO on `127.0.0.1` only; the API binds to `API_HOST` (default `127.0.0.1`); `.env.example` lists only settings the code reads.

## 1.1.0 — live-model experiments (2026-11-05 … 2026-11-08)

### Template fix (2026-11-08)

- `propose_sql` without `sql` parses the user's own message as well as the model's `intent` (the loop passes `user_text` in the tool context), so a period the model dropped is still found.
- Asks the template cannot express go back to the model as `UNSUPPORTED_INTENT` with "write the SELECT yourself", instead of a clarify that ends the turn. That covers rankings, comparisons and shares, units/counts/averages, months/weeks/days/dates or every year, channel/customers/promotions/inventory/returns, a category or brand filter, and a whole year without a quarter. When no year, date or "each year" is named, the hint adds "call `ask_user` first if the answer depends on a period". One-quarter margin/sales questions with no period still clarify.
- "store region" parses as the region grouping.
- S100 after the fix (`eval/reports/suite100-compare-20261109-0104.md`):
  - `qwen3-coder:30b` **56 → 70/100** (template-clarify misses 22 → 0);
  - `gpt-oss:20b` (medium) **84 → 91/100** (template-clarify misses 5 → 0).
  - Both models still pass all aggregates and refusals. Remaining `gpt-oss` misses are SQL errors (4), no result (3), one write without a preview, and one turn lost to `LLM_UNAVAILABLE`. Tests in `tests/test_phase6a.py`.

### S100 single-turn suite (2026-11-07)

- `eval/suite100.py` contains 100 single-turn questions: 85 with golden SQL, 5 that must be refused, 5 writes that must stop at a preview, and 5 ambiguous questions that must be clarified. `make eval-suite` (`eval/run_suite_local.py`) is resumable per case and supports `--tag` and `--compare`. Tests are in `tests/test_suite100.py`.
- Results: `gpt-oss:20b` (medium) **84/100**, `qwen3-coder:30b` **56/100**. Both models passed all aggregates, refusals and write previews.

### Model A/B (2026-11-06)

- Optional `LLM_REASONING_EFFORT` (sent only when set), recorded in eval reports.
- E1–E8 live: `gpt-oss:20b` 2/7 final answers vs `qwen3-coder:30b` 1/7.
  - `gpt-oss` writes better SQL (it aggregates each fact before joining and handles fiscal quarters through `dim_date`).
  - It is 2.7× slower and lost 3 turns to tool calls Ollama could not parse.

### Live-model context (2026-11-05)

- The system prompt carries:
  - the whole owner glossary (or the top retrieved terms above `GLOSSARY_INLINE_MAX`);
  - every value of low-cardinality string columns (≤ 12 distinct values, name-like columns skipped, values sanitized).
- Owner glossary grows from 6 to 13 terms.
- `make eval-local` adds a **final answer** score (golden values found in the last answer). Tests are in `tests/test_agent_context.py`.

## 1.0.0 — evaluation and demo readiness (2026-11-04)

- The SF1-scale generator is decorrelated (each key hashed independently), so every golden scenario has a real answer.
- Reads register only the referenced mart tables. A process write lock serializes Iceberg commits. Semantic chunks are tagged with the catalog schema hash.
- `propose_sql`:
  - takes a region slot (an unknown or vague region triggers a clarify);
  - reuses the previous slots for "same but …" follow-ups.
- Glossary `sql_fragment` is validated as one unqualified scalar expression (`GLOSSARY_INVALID`). "Approve all …" is refused (`BULK_WRITE_DENIED`).
- `MockLlm` scripts E2–E7 (`services/agent/llm/mock_script.py`).
- Evaluation:
  - `eval/test_conversations.py` (E1–E8);
  - `eval/test_negatives.py` (N1–N8);
  - `eval/test_demo_script.py`;
  - `make eval-local` (live matrix).
- Ops: `make doctor`, `make demo-reset`, `GET /v1/metrics`, and a JSON event log line per turn.
- Fixes from the first live run:
  - the prompt lists every column;
  - live `MAX_TOOL_ROUNDS=10`;
  - a placeholder `promo_id ≤ 0` is ignored;
  - a non-UUID `audit_id` means the latest write.

## 0.6.0 — contract gaps closed (2026-11-01)

- **Write path:**
  - dry-run count and ordered pre-image at propose time and again at commit, on the same snapshot;
  - `preview_hash = sha256(SQL + pre-image hash)`;
  - `STALE_PREVIEW` / `WRITE_CONFLICT` (409) instead of committing zero or different rows;
  - audit `row_keys` carry before/after values.
- **Confirm tokens** are bound to session, tenant, purpose (`write` | `restore`) and audit (`002_phase6a.sql`). A mismatch returns 403 `TOKEN_BINDING` and leaves the token usable.
- **`propose_write`** resolves the promotion from the utterance; an ambiguous match triggers a clarify, and a non-draft promotion gets no token.
- **Undo:** `restore_write` produces a preview and a token, then `POST /restore` applies it. It uses a snapshot rollback when the table has not moved since the write, and otherwise an inverse keyed UPDATE.
- **Session state:**
  - tool calls are persisted with tokens redacted, and replayed in order;
  - the working set is filled in;
  - a catalog schema-hash change resets the session.
- **Reads** are audited with provider and model; the user's `LIMIT` is capped; the read timeout is enforced.
- **Policy on the sqlglot AST:** AND-only keyed `WHERE`; `SUM(on_hand_qty)` is resolved through CTEs.
- **`propose_sql`** uses glossary-template slot filling or model SQL, both qualified against the live catalog.

## 0.5.0 — agent stack (2026-09-22)

- **Semantic index:** `nomic-embed-text` embeddings stored in pgvector (`make embed`).
- **Agent:**
  - tool loop with Ollama and mock adapters;
  - the model has no write tool.
- **API and UI:**
  - FastAPI `/v1` with SSE turns, confirm, restore and health;
  - chat UI at `/`.
- **Policy:**
  - sqlglot gates and write allow-list;
  - DuckDB read/write/rollback with Iceberg snapshots.
- **Control plane:**
  - Postgres schema (sessions, messages, audit, tokens, glossary, allow-list, semantic chunks);
  - HMAC-hashed single-use confirm tokens.
- **Warehouse:**
  - TINY and SF1-scale Iceberg mart on MinIO;
  - catalog and executor;
  - golden SQL E1–E8.

## 0.1.0 — design and skeleton (2026-08-19 … 2026-09-03)

- Product direction (ADR 0001) and engineering defaults (ADR 0003): Iceberg + DuckDB + MinIO, Postgres + pgvector, local Ollama, confirm-gated writes.
- Retail domain on TPC-DS-shaped data with the E1–E8 acceptance scenarios (ADR 0004).
- Repository skeleton, Compose stack, Makefile, smoke tests.
