# Local LLM runbook (Ollama on host)

**POC lock:** `LLM_PROVIDER=ollama` only. Do not put model weights inside the MinIO/Postgres Compose network.

## 0. Host prerequisites (this machine)

| Need | Status / action |
|------|-----------------|
| Docker Compose plugin | User install: `~/.docker/cli-plugins/docker-compose` (v2). Then `docker compose version` works. |
| Docker daemon access | Your user must be in the `docker` group. One-time (needs your password): `sudo usermod -aG docker $USER` then **log out/in**. Until then `make compose-up` fails with permission denied on `/var/run/docker.sock`. |
| Ollama | User install under `~/.local` (no root). `PATH` + `LD_LIBRARY_PATH` added to `~/.bashrc`. |

Start Ollama (if not already running):

```bash
export PATH="$HOME/.local/bin:$PATH"
export LD_LIBRARY_PATH="$HOME/.local/lib/ollama${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
OLLAMA_CONTEXT_LENGTH=16384 OLLAMA_KEEP_ALIVE=60m ollama serve   # leave running in a terminal
```

`OLLAMA_CONTEXT_LENGTH=16384` matters: on a CPU-only host Ollama defaults to a 4096-token
context, and the tool schemas plus replayed tool history overflow it silently (the model then
loses the start of the conversation). `OLLAMA_KEEP_ALIVE=60m` keeps the 30B model loaded
between demo turns. CPU-only, expect ~40 prompt tokens/s — one agent turn is 1–3 minutes; set
`LLM_TIMEOUT_SEC` (default 180) higher if a single model call times out. Run the API with
`MAX_TOOL_ROUNDS=10` for the live model: it often spends two or three rounds on
`describe_table` and fixing its SQL, and the default of 6 then ends the turn with
`MAX_ROUNDS` (`make eval-local` sets 10).

## 1. Install Ollama (host)

**Preferred (official, needs sudo):** https://ollama.com/download  

**User-space (no sudo) — used on this host:**

```bash
curl -fsSL -o /tmp/ollama-linux-amd64.tar.zst \
  https://github.com/ollama/ollama/releases/latest/download/ollama-linux-amd64.tar.zst
mkdir -p ~/.local
tar --zstd -xf /tmp/ollama-linux-amd64.tar.zst -C ~/.local
export PATH="$HOME/.local/bin:$PATH"
export LD_LIBRARY_PATH="$HOME/.local/lib/ollama${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
```

Confirm the daemon listens on `11434`:

```bash
curl -s http://127.0.0.1:11434/v1/models | head
```

## 2. Pull models

Default (24–32 GB RAM class — this host has ~31 GiB):

```bash
ollama pull qwen3-coder:30b
ollama pull nomic-embed-text
```

Constrained laptop (≈16 GB RAM):

```bash
ollama pull qwen2.5-coder:7b
ollama pull nomic-embed-text
```

Then set in `.env`:

```bash
LLM_MODEL=qwen2.5-coder:7b
```

## 3. Verify

```bash
make ollama-check
curl -s http://127.0.0.1:11434/v1/models
make doctor          # full readiness: Postgres, MinIO, mart, goldens, index, Ollama tags + embedding dim
make eval-local      # E1–E8 against the live model → eval/reports/eval-local-<time>.md (slow on CPU)
```

Both the chat tag and `nomic-embed-text` should appear. Optional: `OLLAMA_NUM_PARALLEL=1` so DuckDB and the model do not OOM together.

## 4. URLs for the app

| Where the API runs | `LLM_BASE_URL` |
|--------------------|----------------|
| On the host (dev) | `http://127.0.0.1:11434/v1` |
| Inside Docker Compose | `http://host.docker.internal:11434/v1` |

On Linux Compose, add to the future API service:

```yaml
extra_hosts:
  - "host.docker.internal:host-gateway"
```

## 5. Failure modes

- Ollama down → API may still start; `/health` must report not ok; turns fail closed (no silent cloud fallback).
- Wrong model tag → pull again; tags are re-checked at implement time (ADR 0003).
- Embedding model changed → rebuild semantic index (`make embed` in Phase 4).
- Compose up permission denied → add user to `docker` group (see §0).

## 6. Phase 0 checklist

- [x] Docker Compose plugin available (`docker compose version`)
- [ ] User in `docker` group → `make compose-up` works
- [x] Ollama installed on host (`~/.local/bin/ollama`)
- [x] Chat model pulled (`qwen3-coder:30b`)
- [x] `nomic-embed-text` pulled
- [x] `make ollama-check` passes with **both** models listed

Compose (`make compose-up`) does **not** replace the Ollama step.
