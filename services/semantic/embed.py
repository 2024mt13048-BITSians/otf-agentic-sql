"""Ollama embedding client."""

from __future__ import annotations

import os
from typing import Sequence

import httpx

# nomic-embed-text default
EMBED_DIM = 768


class EmbedError(RuntimeError):
    pass


def embedding_base_url() -> str:
    # reuse LLM host; Ollama embeddings at /api/embeddings
    base = os.environ.get("LLM_BASE_URL", "http://127.0.0.1:11434/v1")
    # strip /v1 → host root
    if base.rstrip("/").endswith("/v1"):
        return base.rstrip("/")[:-3]
    return "http://127.0.0.1:11434"


def embedding_model() -> str:
    return os.environ.get("EMBEDDING_MODEL", "nomic-embed-text")


def embed_texts(texts: Sequence[str], *, timeout: float = 120.0) -> list[list[float]]:
    if not texts:
        return []
    model = embedding_model()
    url = embedding_base_url().rstrip("/") + "/api/embeddings"
    out: list[list[float]] = []
    with httpx.Client(timeout=timeout) as client:
        for text in texts:
            resp = client.post(url, json={"model": model, "prompt": text})
            if resp.status_code >= 400:
                raise EmbedError(f"embed failed {resp.status_code}: {resp.text[:200]}")
            data = resp.json()
            vec = data.get("embedding")
            if not vec:
                raise EmbedError("empty embedding")
            if len(vec) != EMBED_DIM:
                # allow alternate dims but record
                if not out:
                    # first vector sets expected — still store; migrate note
                    pass
            out.append([float(x) for x in vec])
    return out


def embed_one(text: str) -> list[float]:
    return embed_texts([text])[0]
