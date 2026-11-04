"""Phase 0 smoke tests — no LLM, no Docker required."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_repo_layout_packages_exist() -> None:
    required = [
        "apps/chat",
        "services/control_api",
        "services/agent",
        "services/agent/llm",
        "services/agent/tools",
        "services/semantic",
        "services/catalog",
        "services/policy",
        "services/execution",
        "services/control_store",
        "warehouse",
        "eval",
        "contracts",
        "deploy",
    ]
    missing = [p for p in required if not (ROOT / p).is_dir()]
    assert not missing, f"missing packages: {missing}"


def test_phase0_scaffold_files_exist() -> None:
    required_files = [
        "deploy/compose.yaml",
        ".env.example",
        "Makefile",
        "pyproject.toml",
        "docs/runbooks/llm-local.md",
        "contracts/openapi.yaml",
        "contracts/tools.schema.json",
    ]
    missing = [p for p in required_files if not (ROOT / p).is_file()]
    assert not missing, f"missing files: {missing}"


def test_env_example_has_ollama_keys() -> None:
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    for key in (
        "LLM_PROVIDER=ollama",
        "LLM_BASE_URL=",
        "LLM_MODEL=",
        "EMBEDDING_MODEL=nomic-embed-text",
        "UVICORN_WORKERS=1",
        "POSTGRES_DSN=",
        "MINIO_ENDPOINT=",
        "ICEBERG_WAREHOUSE=",
    ):
        assert key in text, f"missing {key} in .env.example"


def test_compose_mentions_postgres_and_minio() -> None:
    text = (ROOT / "deploy/compose.yaml").read_text(encoding="utf-8")
    assert "pgvector" in text
    assert "minio" in text.lower()
    # Host-only LLM: no Ollama *service* in compose (comments may mention it).
    assert "\n  ollama:" not in text
    assert "image: ollama" not in text.lower()
