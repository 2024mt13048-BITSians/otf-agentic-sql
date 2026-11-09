"""Model context (owner glossary + column sample values in the system prompt) and eval answer scoring."""

from __future__ import annotations

import os

import pytest

os.environ["MOCK_LLM"] = "1"
os.environ.setdefault("LLM_PROVIDER", "mock")

from eval.conversations import GOLDEN, answer_match, value_score  # noqa: E402
from services.agent import loop  # noqa: E402
from services.catalog.iceberg_catalog import current_version  # noqa: E402
from services.control_store.migrate import apply_migrations  # noqa: E402
from services.control_store.seed_control import seed_control  # noqa: E402


@pytest.fixture(scope="module")
def seeded():
    try:
        apply_migrations()
        seed_control("demo")
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"postgres: {exc}")
    return current_version()


def test_prompt_lists_low_cardinality_values_not_names(seeded) -> None:
    prompt = loop._system_prompt("demo", "anything", seeded)
    assert "category [Apparel|Books|Electronics|Grocery|Home|Sports]" in prompt
    assert "region [East|West]" in prompt
    assert "channel [store|web]" in prompt
    assert "item_name," in prompt and "item_name [" not in prompt
    assert "promo_name [" not in prompt


def test_prompt_inlines_whole_small_glossary(seeded) -> None:
    prompt = loop._system_prompt("demo", "anything", seeded)
    for term_id in ("sales", "same_store", "return_rate", "promo_lift", "new_customer", "anonymous_customer"):
        assert f"({term_id}):" in prompt
    assert "never use it for sales or revenue" in prompt


def test_large_glossary_falls_back_to_retrieved_terms(seeded, monkeypatch) -> None:
    monkeypatch.setenv("GLOSSARY_INLINE_MAX", "2")
    lines = loop._glossary_lines("demo", "return rate by store")
    assert any("(return_rate):" in line for line in lines)
    assert not any("(markdown):" in line for line in lines)


def test_prompt_is_stable_across_turns(seeded) -> None:
    # Same prefix every turn keeps the local model's prompt cache warm.
    assert loop._system_prompt("demo", "first question", seeded) == loop._system_prompt(
        "demo", "As of 2001-12-01", seeded
    )


def test_value_score_ignores_names_order_and_extra_columns() -> None:
    golden_cols = ["store_id", "store_name", "return_rate"]
    golden = [(3, "Store 3", 0.0412), (7, "Store 7", 0.0398)]
    model = [("Store 7", 0.0398, 120.0, 7), ("Store 3", 0.04121, 99.0, 3)]
    assert value_score(golden_cols, golden, model) == (2, 2)


def test_value_score_accepts_percent_and_rejects_wrong_numbers() -> None:
    cols = ["region", "weeks_of_supply"]
    golden = [("East", 0.25), ("West", 0.5)]
    assert value_score(cols, golden, [("East", 25.0), ("West", 50.0)]) == (2, 2)
    assert value_score(cols, golden, [("East", 0.3), ("West", 0.7)]) == (0, 2)


def test_value_score_skips_key_columns() -> None:
    cols = ["store_id", "fiscal_week", "pct_change"]
    assert value_score(cols, [(10, 5, -0.12)], [(-0.12,)]) == (1, 1)


def test_answer_match_golden_against_itself(seeded) -> None:
    sql = (GOLDEN / "e7.sql").read_text(encoding="utf-8")
    found, total = answer_match(sql, "e7")
    assert total > 0 and found == total
