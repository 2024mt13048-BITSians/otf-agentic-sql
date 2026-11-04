# LLM dual-runtime + per-phase automation

**Feature slug:** `otf-agentic-sql`  
**Status:** Draft for HLD  
**Related:** [plan.md](plan.md), [architecture.md](../../../architecture.md) §10–12, [ADR 0003](../../../decisions/0003-v1-engineering-defaults.md)

This file answers three questions: (1) automate every implementation phase; (2) one agent adapter that **defaults to Ollama for the internal POC**, with an optional cloud URL later; (3) which Ollama model to use and how to set it up.

**POC lock (2026-09-03):** LLM = **Ollama**. No Jira epic — internal POC for author + manager only.

---

## 1. One agent, Ollama-first (cloud optional later)

The **agent is always the same process** (POC: on the laptop next to DuckDB). Completion + embeddings go through **one OpenAI-compatible HTTP adapter**. **POC default is Ollama.** A cloud base URL remains a config option so we do not fork codebases later.

```mermaid
flowchart TB
  UI[Chat UI] --> API[Control API]
  API --> AG[Agent runtime — tools, policy, skills]
  AG --> TOOLS[Catalog / SQL / write tools]
  TOOLS --> POL[Policy gate]
  POL --> DDB[DuckDB + Iceberg]
  AG --> ADAPT[LLM adapter]
  ADAPT -->|POC default| OLLAMA[Ollama on localhost:11434]
  ADAPT -.->|optional later| CLOUD[Remote OpenAI-compatible API]
  AG --> EMB[Embedding adapter]
  EMB --> E2[Ollama nomic-embed-text]
```

| Config name (LLD will freeze types) | POC (Ollama) | Optional later (cloud) |
|-------------------------------------|--------------|-------------------------|
| `LLM_PROVIDER` | `ollama` | `openai_compatible` |
| `LLM_BASE_URL` | `http://127.0.0.1:11434/v1` | vendor URL |
| `LLM_MODEL` | see §2 tiers | configured cloud chat model |
| `LLM_API_KEY` | unused | secret via env, never git |
| `EMBEDDING_PROVIDER` | `ollama` | `openai_compatible` |
| `EMBEDDING_MODEL` | `nomic-embed-text` | vendor embed model |

**Invariants**

- Tools are **JSON-schema bound** on the adapter; policy still runs in Python (WB-POL-01). A weak local model cannot bypass allow-list.
- Prompts and tool names stay stable if a cloud profile is added later.
- Context **budget** uses `LLM_PROFILE=local_default` (aggressive warm-pack truncation).
- Health check at API startup: fail fast with “pull model X / start Ollama” rather than hanging the first turn.
- Record `llm.provider` + `llm.model` on every audit turn.

**POC product default:** `LLM_PROVIDER=ollama` always. If Ollama is down, API starts in **degraded** mode (catalog/SQL tools + mock eval only) — do not silently fall back to a cloud API.

---

## 2. Ollama model choice

Goal: **tool-calling + SQL**, not general chat. Coder / instruct models beat base chat models. **Ollama** is the POC runtime (OpenAI-compatible `/v1`). LM Studio is fine for humans; the assistant talks to **Ollama’s API**.

### Recommended default

| Hardware | Chat model (Ollama tag, verify at implement time) | Why |
|----------|-----------------------------------------------------|-----|
| **Default (24–32 GB RAM or ≥16 GB VRAM)** | `qwen3-coder:30b` (MoE; ~18 GB disk, ~25 GB RAM class) | Strongest practical local SQL+tools for this POC |
| **Constrained laptop (16 GB RAM / 8 GB VRAM)** | `qwen2.5-coder:7b` or `qwen3:8b` | Fits; more clarifications; weaker warehouse SQL |
| **Comfortable workstation (32 GB+ / 24 GB VRAM)** | Dense `qwen3.6:27b` Q4 if available, else keep `qwen3-coder:30b` | Better colleague-quality SQL |
| **Do not use as default** | Tiny general chat (≤3B), autocomplete-only models | Weak JSON tool calls |

**Embeddings:** `nomic-embed-text` via Ollama. **Rebuild the index** if the embedding model changes.

**License / TPT:** Qwen, Ollama, nomic-embed-text on the HLD TPT table.

**Live eval:** `make eval-local` (Ollama). Merge gate remains **mock LLM** + deterministic tests — no GPU required for CI. Cloud eval is out of POC scope.

---

## 3. Local setup plan

### 3.1 Host (once)

1. Install **Ollama** for the OS (native, not inside the MinIO/Postgres compose network — GPU/Metal must see the host).  
2. `ollama pull <chat-tag>` and `ollama pull nomic-embed-text`.  
3. Confirm `curl http://127.0.0.1:11434/v1/models` lists both.  
4. Optional: `OLLAMA_NUM_PARALLEL=1` so DuckDB and the model do not OOM together.

Compose **does not** bundle the weights. Document: “Ollama on host, API in Compose uses `host.docker.internal:11434` (Linux: extra_hosts).”

### 3.2 App config

Copy `.env.example`:

```bash
LLM_PROVIDER=ollama
LLM_BASE_URL=http://127.0.0.1:11434/v1
LLM_MODEL=qwen3-coder:30b
EMBEDDING_PROVIDER=ollama
EMBEDDING_MODEL=nomic-embed-text
LLM_PROFILE=local_default   # selects token budget
```

Optional later (not POC — keep adapter capable, do not document as required):

```bash
# LLM_PROVIDER=openai_compatible
# ... only if we reopen cloud LLM after the internal POC
```

### 3.3 Integration plan (code)

| Step | Anchor | Work |
|------|--------|------|
| 1 | `services/agent/llm/adapter.py` | `complete(messages, tools, schema) → assistant | tool_calls` |
| 2 | `services/agent/llm/openai_compat.py` | HTTP `/v1/chat/completions` — used for **both** cloud and Ollama |
| 3 | `services/agent/llm/profiles.py` | Token budgets, temperature (low for SQL), max tool rounds |
| 4 | `services/semantic/embed.py` | Same URL pattern for `/v1/embeddings` |
| 5 | `services/control_api/` | Startup probe; surface provider in `/health` |
| 6 | `eval/` | `--provider mock|ollama|openai_compatible` |
| 7 | Docs | `docs/runbooks/llm-local.md` (pull, GPU, docker host URL) |

Ollama already speaks OpenAI `/v1`, so **one HTTP client**, two URLs. Do not add a second proprietary SDK unless a vendor forces it (keep behind the adapter).

### 3.4 Local-specific product behavior

- Longer **progress** stages (generate vs scan).  
- If the model emits invalid tool JSON: one repair turn, then `ask_user` — never execute guessed SQL.  
- Smaller `max_tool_rounds` on `local_default` to avoid loops (see local-agent-core class failure mode).  
- Eval thresholds for local may be **lower** on S3/S5 SQL exact-match; **policy negatives stay 100%** (they do not depend on the model).

---

## 4. Automation at every implementation phase

Principle: **most gates need no LLM**. Policy, catalog, seed, and tokens are deterministic. Conversation eval is a **separate, optional** job.

| Phase | Automated gates (CI always) | Optional / nightly |
|-------|-----------------------------|--------------------|
| **0 Skeleton** | `compose config`, lint, empty pytest, license/secret scan on tree | — |
| **1 Warehouse** | Seed idempotent; catalog contract test vs `scenarios` column lists; partition smoke | — |
| **2 Control** | DB migrate; session CRUD; confirm-token reuse rejected; every table has `tenant_id` | Backup/restore script dry-run |
| **3 Policy + DuckDB** | Golden SQL: allow, deny unbounded UPDATE, deny S5 write, S3 status transition, S7 blocking waiver, LIMIT injected | — |
| **4 Semantic** | Glossary hit tests; injection characters stripped; index has no fact-row payloads; catalog version busts cache | Rebuild embeddings (needs embed provider) |
| **5 Agent + UI** | **Mock LLM** scripted tool calls for S1 read + S1 write confirm; API contract tests; UI not talking to DuckDB | Live `eval --provider ollama` / cloud |
| **6 Eval + recovery** | Snapshot undo test; warehouse reset; mock S1–S7 traces | Full S1–S7 live both providers |

**Make / CI targets (to create in Phase 0)**

```text
make lint
make test            # unit + policy + catalog — no network, no LLM
make test-contract   # OpenAPI/tool schema snapshots
make eval-mock       # recorded fake completions
make eval-local      # requires Ollama; not required to merge
make eval-cloud      # requires secrets; nightly
make seed            # iceberg demo
make compose-up
```

**Mock LLM:** fixture JSON of `tool_calls` / text per scenario turn. This is the **merge gate**. Live models prove quality; mocks prove the loop and policy.

**CI matrix:** Ubuntu, Python 3.12, Compose Postgres+MinIO. No GPU runners required for merge.

---

## 5. Traceability

| ID | Statement |
|----|-----------|
| WB-LLM-01 | Single adapter; `LLM_PROVIDER` selects cloud vs Ollama; no forked agent. |
| WB-LLM-02 | Policy executes in-process regardless of provider. |
| WB-LLM-03 | Startup health check for configured provider. |
| WB-LLM-04 | Audit stores provider + model id. |
| WB-EV-02 | Merge CI is mock + deterministic tests; live local/cloud eval is optional/nightly. |
| WB-EV-03 | Switching embedding model rebuilds the vector index. |
