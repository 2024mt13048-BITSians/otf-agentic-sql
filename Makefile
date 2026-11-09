# otf-agentic-sql — local developer targets
# Design: docs/design/LLD.md · Plan: docs/plan.md

COMPOSE := docker compose -f deploy/compose.yaml --env-file .env.example
PYTHON  := $(shell if [ -x .venv/bin/python ]; then echo .venv/bin/python; else echo python3; fi)
PYTEST  := $(PYTHON) -m pytest

.PHONY: help lint test compose-config compose-up compose-down migrate seed seed-sf1 seed-control embed api eval-mock eval-local eval-suite ollama-check query golden-fingerprints golden-check doctor demo-reset

help:
	@echo "Targets: lint test compose-config compose-up compose-down migrate seed seed-sf1 seed-control embed api eval-mock eval-local eval-suite ollama-check query golden-fingerprints golden-check doctor demo-reset"

lint:
	$(PYTHON) -m compileall -q apps services warehouse eval contracts tests
	@echo "lint: compileall OK"

test:
	$(PYTEST) -q

compose-config:
	$(COMPOSE) config >/dev/null
	@echo "compose-config: OK"

compose-up:
	$(COMPOSE) up -d
	@echo "compose-up: postgres + minio (Ollama stays on host)"

compose-down:
	$(COMPOSE) down

migrate:
	$(PYTHON) -m services.control_store.migrate
	@echo "migrate: control schema applied"

seed-control:
	$(PYTHON) -m services.control_store.seed_control
	@echo "seed-control: glossary + allow_list"

seed:
	TPC_DS_TINY=1 $(PYTHON) -m warehouse.seed
	@echo "seed: TINY mart on MinIO Iceberg"

seed-sf1:
	TPC_DS_TINY=0 TPC_DS_SCALE=1 $(PYTHON) -m warehouse.seed
	@echo "seed: SF1-scale mart on MinIO Iceberg"

query:
	$(PYTHON) scripts/query_mart.py $(ARGS)

# Expected golden results per seed scale (tiny + sf1), built in memory — no reseed needed
golden-fingerprints:
	$(PYTHON) -m eval.fingerprint --write

# Compare the live mart against the expected results for its seeded scale
golden-check:
	$(PYTHON) -m eval.fingerprint --check

embed:
	$(PYTHON) -m services.semantic.index
	@echo "embed: semantic_chunks rebuilt"

api:
	UVICORN_WORKERS=1 $(PYTHON) -m services.control_api.main

# Merge gate: scripted MockLlm, no model needed
eval-mock:
	MOCK_LLM=1 LLM_PROVIDER=mock $(PYTHON) -m eval.run_eval_mock
	@echo "eval-mock: OK"

# Live Ollama, slow on CPU; reports under eval/reports/. E1–E8 conversations:
eval-local:
	$(PYTHON) -m eval.run_eval_local $(ARGS)

# Live Ollama, S100 single-turn suite (resumable; ARGS="--compare a.jsonl b.jsonl" for a side-by-side):
eval-suite:
	$(PYTHON) -m eval.run_suite_local $(ARGS)

doctor:
	$(PYTHON) scripts/doctor.py

demo-reset:
	$(PYTHON) -m warehouse.demo_reset

ollama-check:
	@curl -sf http://127.0.0.1:11434/v1/models >/dev/null \
		&& echo "ollama-check: /v1/models reachable" \
		|| (echo "ollama-check: Ollama not reachable — see docs/runbooks/llm-local.md"; exit 1)
