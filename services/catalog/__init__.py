"""Iceberg catalog connector — list/describe/snapshots (Phase 1)."""

from services.catalog.iceberg_catalog import (
    describe_table,
    list_tables,
    list_tables_dicts,
    load_catalog,
    snapshots,
)

__all__ = [
    "describe_table",
    "list_tables",
    "list_tables_dicts",
    "load_catalog",
    "snapshots",
]