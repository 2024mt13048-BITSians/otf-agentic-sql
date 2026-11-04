"""Eval fixtures — mock LLM, a live API client, and promotions at their seed snapshot."""

from __future__ import annotations

import os

import pytest

os.environ["MOCK_LLM"] = "1"
os.environ.setdefault("LLM_PROVIDER", "mock")


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from services.control_api.main import app
    from services.control_store.migrate import apply_migrations
    from services.control_store.seed_control import seed_control

    try:
        apply_migrations()
        seed_control("demo")
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"postgres: {exc}")
    return TestClient(app)


@pytest.fixture
def seed_promos():
    """`dim_promotion` at its seed snapshot before and after the test, whatever happens."""
    from warehouse.demo_reset import demo_reset

    demo_reset()
    try:
        yield
    finally:
        demo_reset()


@pytest.fixture(scope="module")
def expected():
    from eval.fingerprint import expected_for, seeded_scale

    found = expected_for(seeded_scale())
    if found is None:
        pytest.fail(f"no golden fingerprints for seeded scale {seeded_scale()!r}")
    return found
