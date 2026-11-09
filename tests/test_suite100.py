"""S100 suite shape and the live-suite scorer (no LLM, no warehouse)."""

from __future__ import annotations

from collections import Counter

from eval.run_suite_local import close, value_match
from eval.suite100 import CASES


def test_suite_has_100_unique_cases_with_goldens_for_results() -> None:
    assert len(CASES) == 100
    assert len({c.id for c in CASES}) == 100
    assert Counter(c.expect for c in CASES) == {"result": 85, "refuse": 5, "preview": 5, "clarify": 5}
    for c in CASES:
        assert bool(c.golden) == (c.expect == "result"), c.id
        assert c.golden == "" or c.golden.lstrip().upper().startswith(("SELECT", "WITH")), c.id
        assert c.expect != "preview" or c.preview_has, c.id


def test_close_accepts_rounding_and_percent_but_not_neighbours() -> None:
    assert close(0.4718, 0.47181722)
    assert close(0.47, 0.47181722)
    assert close(47.18, 0.47181722)
    assert close(47, 0.47181722)
    assert close(149_400_000, 149_365_480)
    assert not close(0.025, 0.0228)
    assert not close(0.003, 0.0011)
    assert not close(150_500_000, 149_365_480)


def test_value_match_ignores_keys_order_and_extra_columns() -> None:
    golden_cols = ["store_id", "sales"]
    golden_rows = [(9, 4224135.0), (3, 4100000.0)]
    model_rows = [("Store 3", 4100000.0, 0.1), ("Store 9", 4224135.0, 0.2)]
    assert value_match(golden_cols, golden_rows, model_rows) == (2, 2)
    assert value_match(golden_cols, golden_rows, [("Store 9", 4224135.0)]) == (1, 2)
