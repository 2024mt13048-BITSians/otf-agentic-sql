"""Postgres connection helpers for the control plane."""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Iterator

import psycopg
from psycopg.rows import dict_row


def dsn() -> str:
    return os.environ.get(
        "POSTGRES_DSN",
        "postgresql://otf:otf_dev_change_me@127.0.0.1:5432/otf_control",
    )


@contextmanager
def connect(*, row_factory=dict_row) -> Iterator[psycopg.Connection]:
    with psycopg.connect(dsn(), row_factory=row_factory) as conn:
        yield conn
