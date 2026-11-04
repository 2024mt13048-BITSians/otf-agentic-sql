"""DuckDB helpers to query Iceberg mart tables (golden SQL + later execution).

Reads via pyiceberg (no DuckDB iceberg extension required), then registers
Arrow batches as `mart.<table>` views in an in-memory DuckDB.
"""

from __future__ import annotations

import duckdb
import pyarrow as pa

from services.catalog.iceberg_catalog import list_tables, load_catalog


def _register(con: duckdb.DuckDBPyConnection, short: str, arrow: pa.Table) -> None:
    con.register(f"_arrow_{short}", arrow)
    con.execute(f"CREATE OR REPLACE VIEW mart.{short} AS SELECT * FROM _arrow_{short};")


def _lock_down(con: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyConnection:
    # Defense in depth behind the SQL policy: no file/network access, no extension
    # loading, and settings cannot be changed back by a query.
    con.execute("SET autoinstall_known_extensions = false;")
    con.execute("SET autoload_known_extensions = false;")
    con.execute("SET enable_external_access = false;")
    con.execute("SET lock_configuration = true;")
    return con


def connect_table(short: str, arrow: pa.Table) -> duckdb.DuckDBPyConnection:
    """Locked-down DuckDB exposing exactly one Arrow scan as `mart.<short>` (write dry runs)."""
    con = duckdb.connect(database=":memory:")
    con.execute("CREATE SCHEMA IF NOT EXISTS mart;")
    _register(con, short, arrow)
    return _lock_down(con)


def connect_mart(only: set[str] | None = None) -> duckdb.DuckDBPyConnection:
    """Open DuckDB with `mart.<table>` views over Iceberg (via pyiceberg).

    `only` limits the scan to those short table names; None loads the whole mart.
    """
    con = duckdb.connect(database=":memory:")
    con.execute("CREATE SCHEMA IF NOT EXISTS mart;")
    cat = load_catalog()
    wanted = {t.lower() for t in only} if only is not None else None
    for card in list_tables("mart"):
        short = card.name.split(".", 1)[1]
        if wanted is not None and short.lower() not in wanted:
            continue
        _register(con, short, cat.load_table(card.name).scan().to_arrow())
    return _lock_down(con)
