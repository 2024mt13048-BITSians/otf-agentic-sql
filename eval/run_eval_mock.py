"""Run the mock conversation gates — E1–E8, negatives N1–N8, Phase 6a write/restore/session —
with no live Ollama."""

from __future__ import annotations

import os
import sys


class _SkipCounter:
    """A skipped gate is not a pass (e.g. every test skips when Postgres is down)."""

    def __init__(self) -> None:
        self.skipped = 0

    def pytest_runtest_logreport(self, report) -> None:  # noqa: ANN001
        if report.skipped:
            self.skipped += 1


def main() -> int:
    os.environ["MOCK_LLM"] = "1"
    os.environ["LLM_PROVIDER"] = "mock"
    import pytest

    rc = pytest.main(
        [
            "-q",
            "tests/test_api_mock.py",
            "tests/test_phase6a.py",
            "tests/test_policy_exec.py::test_deny_sum_on_hand",
            "eval/test_conversations.py",
            "eval/test_negatives.py",
            "eval/test_demo_script.py",
        ],
        plugins=[counter := _SkipCounter()],
    )
    if rc == 0 and counter.skipped:
        print(f"eval-mock: {counter.skipped} test(s) skipped — failing the gate")
        return 1
    return int(rc)


if __name__ == "__main__":
    raise SystemExit(main())
