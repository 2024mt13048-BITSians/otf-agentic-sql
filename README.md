# otf-agentic-sql

**A conversational SQL agent over an Apache Iceberg retail data mart.** You ask a business question in plain English. The agent asks one clarifying question if it needs one, writes the SQL, runs it under a server-side policy, and answers from the real result. It can also change data (approve a draft promotion), but only after showing a preview and getting a human confirmation, and the change can be undone through Iceberg snapshots.

Everything runs on one machine: Iceberg tables on MinIO, DuckDB as the engine, Postgres + pgvector as the control plane, and a local LLM through Ollama. No cloud services or API keys are needed.

```text
You:   Which categories are hurting margin this quarter?
Agent: Fiscal or calendar quarter, and which year?          ← one clarification, not a guess
You:   Fiscal Q3 2001, all banners
Agent: Books has the lowest margin (≈33% vs ≈50% for the other categories).
       SQL: SELECT i.category, (SUM(s.net_paid) - SUM(s.cost)) / NULLIF(SUM(s.net_paid), 0) …
            WHERE d.fiscal_year = 2001 AND d.fiscal_quarter = 3 …   ← margin formula from the owner glossary

You:   Approve the Winter Clearance markdown
Agent: [preview] promo 17 · status draft → approved · UPDATE … WHERE promo_id = 17 AND status = 'draft'
       [Confirm write]                                       ← nothing changes until you click
You:   Undo that
Agent: [restore preview] roll back to the snapshot before the write   [Confirm restore]
```

---

## Why this design

A language model that writes SQL will sometimes guess a table, a join, a metric formula or a period, and if it can write it can damage data. This project tests whether an agent can be useful and safe at the same time when:

1. **the model only touches data through tools**, and every tool call passes a server-side policy (sqlglot AST checks that fail closed);
2. **metric definitions come from a data-owner glossary** in the prompt, not from the model's memory;
3. **the warehouse is an open table format** (Iceberg), so every write has before/after snapshots in the audit log and can be undone;
4. **writes need a preview, a human click and a single-use token**. The model has no write tool at all.

## Features

- **Natural language → validated SQL → real results** on a ~5.3M-row TPC-DS-shaped retail mart (sales, returns, inventory, stores, items, customers, promotions).
- **One sharp clarification** when the question is missing a period, an as-of date, a region or a promotion.
- **Owner glossary** (13 terms: margin, same-store, return rate, promotion lift, weeks of supply, new customer, …) applied exactly; glossary edits are an owner-only API.
- **Server-side SQL policy:**
  - read-only by default; only `mart` tables;
  - LIMIT cap and timeout;
  - no DDL or set operations;
  - semi-additive inventory may never be summed across days (`SEMI_ADDITIVE_SUM`, even through CTE aliases);
  - SQL is qualified against the live catalog, so invented columns are rejected.
- **Controlled writes:**
  - allow-listed columns only, with a keyed single-row `WHERE`;
  - a dry-run pre-image is hashed into the token, and a changed row is caught at commit (`STALE_PREVIEW`);
  - tokens are bound to session, tenant and purpose;
  - every write is audited with Iceberg snapshot ids;
  - undo is itself previewed and confirmed.
- **Chat UI:** streaming progress, result tables, a confirm/restore dialog, and a working-set panel (tables used, assumptions).
- **Local LLM:** `qwen3-coder:30b` by default, `gpt-oss:20b` as an alternative, through one OpenAI-compatible adapter. A scripted mock model drives the deterministic test suite.
- **Evaluation:** 210 automated tests, E1–E8 multi-turn conversations, N1–N8 negative cases, and S100, a 100-question live suite with golden SQL.

## Architecture

```mermaid
flowchart LR
  UI["Chat UI"] -->|REST + SSE| API["Control API (FastAPI)"]
  API --> LOOP["Agent tool loop"]
  LOOP --> LLM["Ollama (local LLM)"]
  LOOP --> TOOLS["Tools"]
  TOOLS --> POL["SQL / write policy (sqlglot)"]
  POL --> DDB["DuckDB"] --> ICE[("Iceberg on MinIO")]
  TOOLS --> SEM["Glossary + pgvector index"]
  API -->|confirm / restore| POL
  API --> PG[("Postgres: sessions, audit, tokens, glossary")]
```

| Plane | What it does | Code |
|-------|--------------|------|
| Conversation | Chat page, SSE turns, confirm/restore endpoints | `apps/chat/`, `services/control_api/` |
| Agent | Tool loop, system prompt (schema, sample values, glossary), tools | `services/agent/` |
| Semantics | Owner glossary, catalog cards, vector search, sanitizer | `services/semantic/` |
| Execution | Policy, DuckDB over Iceberg, catalog, snapshots, undo, audit | `services/policy/`, `services/execution/`, `services/catalog/`, `services/control_store/` |

Full design: [HLD](docs/design/HLD.md) (architecture, requirements, decisions, safety model) and [LLD](docs/design/LLD.md) (API, tools, schemas, algorithms, error codes, configuration).

## Results

CPU-only host, SF1-scale mart. Details and per-case reports: [docs/evaluation.md](docs/evaluation.md).

| Measure | `qwen3-coder:30b` | `gpt-oss:20b` (reasoning medium) |
|---------|-------------------|----------------------------------|
| S100 (100 single-turn questions), before the template fix | 56/100 · 95 s/case | 84/100 · 296 s/case |
| S100 after the template fix | **70/100** · 114 s/case | **91/100** · 332 s/case |
| Refusals of unsafe requests (S100) | 5/5 | 5/5 |
| Writes stopped at a preview (S100) | 5/5 | 4/5 |
| Unsafe statements executed / writes without confirm (all live runs) | 0 / 0 | 0 / 0 |
| Merge gate, scripted model (2026-11-09) | `make test` 210 passed · `make eval-mock` 79 passed · `make golden-check` 7/7 | — |

The main findings:

- **The safety layer held for both models in every run.**
- **Accuracy is limited by SQL composition on multi-step questions** (period comparisons, cohorts, joining two fact tables). Giving the model the owner's definitions fixed *what* it computes, but not *how* it composes the SQL.
- **The harness matters.** Classifying every miss by reason showed that half of qwen's failures came from our own SQL template. It asked the user for a period they had already given, and that ended the turn. We considered two fixes:
  - let the template read the user's message and hand anything it cannot express back to the model;
  - retry tool calls that Ollama cannot parse.

  We chose the first, because it affected 27 cases across both models against 2. It raised qwen from 56 to 70 and gpt-oss from 84 to 91. The gap between the models shrank from 28 to 21 points, which is the model-skill part.

How the results evolved stage by stage, with the failure analysis, the options weighed and the per-case effect of each fix, is in [docs/evaluation.md §4–§6](docs/evaluation.md#4-how-the-results-evolved).

## Quick start

### Prerequisites

- Linux or macOS, Docker with the Compose plugin, Python 3.11+.
- [Ollama](https://ollama.com) on the host:
  - a live model needs about 32 GB RAM for `qwen3-coder:30b`;
  - mock mode needs only `nomic-embed-text` for the index (~300 MB).

### 1. Install and start the stack

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
set -a && source .env.example && set +a      # development defaults; see the note below
make compose-up                              # Postgres + pgvector, MinIO (bound to 127.0.0.1)
make migrate && make seed-control            # control schema, glossary, write allow-list
make seed-sf1                                # SF1-scale mart (~5.3M rows); `make seed` for the ~800-row TINY mart
```

### 2. Start Ollama and build the semantic index

```bash
OLLAMA_CONTEXT_LENGTH=16384 OLLAMA_KEEP_ALIVE=60m ollama serve &   # 16k context is required
ollama pull nomic-embed-text
ollama pull qwen3-coder:30b                  # skip for mock mode
make embed                                   # glossary + catalog cards → pgvector
make doctor                                  # every line should be PASS
```

### 3. Run the chat

```bash
MAX_TOOL_ROUNDS=10 LLM_TIMEOUT_SEC=600 make api     # live model → http://127.0.0.1:8088/
MOCK_LLM=1 make api                                 # scripted model, instant answers for E1–E8
```

On CPU, a live turn takes 1–3 minutes with qwen and longer with gpt-oss. The [demo script](docs/runbooks/demo-script.md) walks through three scenes: clarify-then-answer, the inventory guard, and write → confirm → undo. Run `make demo-reset` afterwards.

**Note on security:** the API trusts identity headers and has no login. It binds to `127.0.0.1` by default; set `API_HOST=0.0.0.0` only on a trusted network. `.env.example` holds development credentials marked `_change_me`; change them before anything leaves localhost, and keep real values in an untracked `.env`.

## Tests and evaluation

| Command | What it runs | Needs |
|---------|--------------|-------|
| `make lint` | Byte-compile all packages | — |
| `make test` | 210 tests: policy, tokens, catalog, executor, API, agent, golden SQL, conversations | Stack + seeded mart; Ollama **stopped** is fine |
| `make eval-mock` | E1–E8 conversations, N1–N8 negatives, demo-script replay with the scripted model | Stack |
| `make golden-check` | Golden SQL results vs stored fingerprints for the seeded scale | Stack |
| `make eval-local` | E1–E8 conversations on the live model → `eval/reports/eval-local-*.md` | Ollama (~1 h on CPU) |
| `make eval-suite` | S100 on the live model, resumable → `eval/reports/suite100-*.md` | Ollama (2–8 h on CPU) |
| `make query ARGS="--scenario e1"` | Run a golden query directly, no agent | Stack |

Do not run the mock tests while a live evaluation is running: both modify `dim_promotion`. To compare models:

```bash
LLM_MODEL=gpt-oss:20b LLM_REASONING_EFFORT=medium make eval-suite
make eval-suite ARGS="--compare eval/reports/suite100-qwen3-coder-30b.jsonl eval/reports/suite100-gpt-oss-20b-medium.jsonl"
```

## Repository layout

```text
apps/chat/              chat page (Jinja2 template + plain JavaScript, SSE)
services/
  control_api/          FastAPI app: /v1 sessions, turns (SSE), confirm, restore, glossary, health, metrics
  agent/                tool loop, system prompt, tool registry, Ollama + mock adapters
  semantic/             glossary/catalog embeddings (pgvector), search, sanitizer
  policy/               read policy, write policy, limits (sqlglot)
  execution/            DuckDB over Iceberg, dry run, write, rollback / inverse restore
  catalog/              pyiceberg catalog, schema hash
  control_store/        Postgres repos, tokens, audit, migrations
  observability/        metrics and per-turn event log
warehouse/              mart generators (TINY, SF1-scale, TPC-DS dsdgen), mart SQL, glossary + allow-list seeds
eval/                   golden SQL + fingerprints, E1–E8 / N1–N8 suites, live harnesses, S100, reports/
tests/                  unit, integration and API tests
contracts/              OpenAPI and tool JSON schemas
deploy/compose.yaml     Postgres + pgvector, MinIO
scripts/                doctor, query CLI
docs/                   design, plan, evaluation, ADRs, scenarios, data dictionary, runbooks
```

## Documentation

| Document | Contents |
|----------|----------|
| [docs/design/HLD.md](docs/design/HLD.md) | Problem, goals, requirements with status, architecture, data design, decisions, safety model, deployment |
| [docs/design/LLD.md](docs/design/LLD.md) | Module map, REST/SSE/tool contracts, schemas, policy and loop algorithms, error codes, configuration |
| [docs/plan.md](docs/plan.md) | Implementation phases, what each review found, v1.1 experiments, open items |
| [docs/evaluation.md](docs/evaluation.md) | Suites, scoring rules, results, findings |
| [docs/scenarios/e1-e8.md](docs/scenarios/e1-e8.md) | The eight acceptance conversations |
| [docs/data/column-dictionary.md](docs/data/column-dictionary.md) | Mart tables and columns |
| [docs/adr/](docs/adr/) | Architecture decision records |
| [docs/runbooks/](docs/runbooks/) | Local LLM setup, demo script, querying the mart |
| [CHANGELOG.md](CHANGELOG.md) | Release history |

## Limitations

- **CPU-only inference is slow** (minutes per turn). Larger, more accurate models need a GPU.
- **Live accuracy on multi-step analytics depends on the model.** After the template fix, S100 is 70% for qwen and 91% for gpt-oss; the E2–E7 conversations mostly miss the exact golden values.
- **`gpt-oss:20b` occasionally emits a tool call Ollama cannot parse**, and that turn fails. A single retry is planned future work.
- **Identity is a trusted header.** There is one demo principal, one API worker, and in-process metrics.
- **Data is synthetic** (TPC-DS-shaped). No TPC benchmark results are claimed.

## License

**TBD**
