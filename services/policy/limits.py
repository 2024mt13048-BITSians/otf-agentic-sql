"""Shared policy limits (env-backed)."""

from __future__ import annotations

import os


def read_max_rows() -> int:
    return int(os.environ.get("READ_MAX_ROWS", "500"))


def write_max_rows() -> int:
    return int(os.environ.get("WRITE_MAX_ROWS", "20"))


def read_timeout_sec() -> int:
    return int(os.environ.get("READ_TIMEOUT_SEC", "60"))
