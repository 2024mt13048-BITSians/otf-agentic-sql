# Local LLM runbook (Ollama on the host)

The agent talks to Ollama's OpenAI-compatible API (`LLM_PROVIDER=ollama`). Ollama runs on the host, not inside the Compose network, so it can use the host's CPU/GPU and memory directly. There is no cloud fallback.

## 1. Install Ollama

**System install (needs sudo):** see <https://ollama.com/download>.

**User-space install (no sudo):**

```bash
curl -fsSL -o /tmp/ollama-linux-amd64.tar.zst \
  https://github.com/ollama/ollama/releases/latest/download/ollama-linux-amd64.tar.zst
mkdir -p ~/.local
tar --zstd -xf /tmp/ollama-linux-amd64.tar.zst -C ~/.local
export PATH="$HOME/.local/bin:$PATH"
export LD_LIBRARY_PATH="$HOME/.local/lib/ollama${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
```

## 2. Start the daemon

```bash
OLLAMA_CONTEXT_LENGTH=16384 OLLAMA_KEEP_ALIVE=60m ollama serve   # leave running
```

- `OLLAMA_CONTEXT_LENGTH=16384` is **required**. On CPU-only hosts Ollama defaults to 4096 tokens; the tool schemas, the system prompt (schema, sample values, glossary) and the replayed tool history overflow it silently, and the model loses the start of the conversation.
- `OLLAMA_KEEP_ALIVE=60m` keeps the model loaded between turns (the first call loads ~18 GB of weights).
- Optional: `OLLAMA_NUM_PARALLEL=1` so DuckDB and the model do not run out of memory together.

## 3. Pull models

| Host | Chat model | Notes |
|------|------------|-------|
| 24–32 GB RAM (default) | `qwen3-coder:30b` | Mixture-of-experts; reliable tool calls; ~115 s per question on CPU (final S100 70/100) |
| Same, accuracy first | `gpt-oss:20b` with `LLM_REASONING_EFFORT=medium` | Better SQL (final S100 91 vs 70/100), ~3× slower (~330 s per question), occasional unparseable tool calls |
| ~16 GB RAM | `qwen2.5-coder:7b` | Fits; weaker warehouse SQL (not evaluated) |

```bash
ollama pull qwen3-coder:30b
ollama pull nomic-embed-text      # embeddings, always needed
ollama pull gpt-oss:20b           # optional alternative
```

Only one 20–30B model fits in 32 GB at a time: `ollama stop <model>` before switching. To use the alternative:

```bash
LLM_MODEL=gpt-oss:20b LLM_REASONING_EFFORT=medium make eval-local   # low|medium|high; leave unset for qwen
```

## 4. Settings for live runs

| Variable | Live value | Why |
|----------|------------|-----|
| `MAX_TOOL_ROUNDS` | `10` | Live models spend rounds on `describe_table` and fixing SQL; 6 (mock default) ends turns with `MAX_ROUNDS` |
| `LLM_TIMEOUT_SEC` | `600` | One CPU completion can exceed the 180 s default |
| `LLM_REASONING_EFFORT` | unset (qwen) / `medium` (gpt-oss) | Sent only when set |

`make eval-local` and `make eval-suite` set the first two themselves.

## 5. Verify

```bash
make ollama-check    # /v1/models reachable
make doctor          # Postgres, MinIO, mart, goldens, index, Ollama tags, embedding dimension
make eval-local      # E1–E8 on the live model → eval/reports/eval-local-<time>.md (about 1 hour on CPU)
```

## 6. URLs

| Where the API runs | `LLM_BASE_URL` |
|--------------------|----------------|
| On the host (default) | `http://127.0.0.1:11434/v1` |
| In a container | `http://host.docker.internal:11434/v1` (on Linux add `extra_hosts: ["host.docker.internal:host-gateway"]`) |

## 7. Failure modes

| Symptom | Cause / fix |
|---------|-------------|
| `/v1/health` `ok: false`, turns end with `LLM_UNAVAILABLE` | Ollama down or model not pulled; start it / `ollama pull` |
| Model forgets the question or ignores tools | Context too small: restart with `OLLAMA_CONTEXT_LENGTH=16384` |
| `LLM_UNAVAILABLE` with "error parsing tool call" | `gpt-oss` put reasoning text in the tool-call JSON; retry the turn (an automatic retry is future work) |
| Turn ends with `MAX_ROUNDS` | Set `MAX_TOOL_ROUNDS=10` |
| Search returns nothing after changing `EMBEDDING_MODEL` | Rebuild the index: `make embed` |
| `make compose-up` permission denied | Add your user to the `docker` group and log in again |
