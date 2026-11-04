"""Read/SQL policy — sqlglot fail-closed gates (Phase 3)."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

import sqlglot
from sqlglot import exp


class PolicyDenied(Exception):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(f"{code}: {message}")


@dataclass
class PolicyResult:
    sql: str
    kind: str  # select | explain | update | merge


MART_SCHEMA = "mart"
_SEMI_ADDITIVE_COLUMNS = frozenset({"on_hand_qty"})
# DuckDB spellings of SUM / list reducers that sqlglot parses as anonymous functions.
_SUM_ALIASES = frozenset(
    {
        "fsum",
        "sumkahan",
        "kahan_sum",
        "sum_no_overflow",
        "list_sum",
        "list_aggregate",
        "array_aggregate",
        "aggregate",
        "list_reduce",
        "array_reduce",
        "reduce",
    }
)
_PLAIN_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _read_max_rows() -> int:
    return int(os.environ.get("READ_MAX_ROWS", "500"))


def parse_statements(sql: str) -> list[exp.Expression]:
    try:
        trees = sqlglot.parse(sql, read="duckdb")
    except sqlglot.errors.ParseError as exc:
        raise PolicyDenied("SQL_PARSE_ERROR", str(exc)) from exc
    trees = [t for t in trees if t is not None]
    if not trees:
        raise PolicyDenied("SQL_PARSE_ERROR", "empty SQL")
    if len(trees) != 1:
        raise PolicyDenied("SQL_PARSE_ERROR", "single statement only")
    return trees


def check_read_or_explain(sql: str) -> PolicyResult:
    """Validate SELECT/EXPLAIN; inject LIMIT if missing."""
    stripped = sql.strip()
    # Strip SQL line comments for head detection
    body = "\n".join(
        ln for ln in stripped.splitlines() if not ln.strip().startswith("--")
    ).strip()
    head = body.split(None, 1)[0].upper() if body else ""

    if head == "EXPLAIN":
        inner_sql = body.split(None, 1)[1] if len(body.split(None, 1)) > 1 else ""
        inner_tree = parse_statements(inner_sql)[0]
        if not isinstance(inner_tree, exp.Select):
            raise PolicyDenied("DDL_OR_FORBIDDEN", "EXPLAIN only for SELECT")
        _check_select(inner_tree)
        limited = _ensure_limit(inner_tree)
        return PolicyResult(
            sql=f"EXPLAIN {limited.sql(dialect='duckdb')}",
            kind="explain",
        )

    tree = parse_statements(sql)[0]

    if isinstance(tree, exp.Select):
        _check_select(tree)
        limited = _ensure_limit(tree)
        return PolicyResult(sql=limited.sql(dialect="duckdb"), kind="select")

    if isinstance(tree, (exp.Update, exp.Merge)):
        raise PolicyDenied(
            "WRITE_REQUIRES_CONFIRM",
            "UPDATE/MERGE must go through write policy + confirm token",
        )

    if isinstance(tree, (exp.Insert, exp.Delete, exp.Drop, exp.Create, exp.Alter, exp.Command)):
        raise PolicyDenied("DDL_OR_FORBIDDEN", f"statement type {type(tree).__name__} denied")

    if head in {
        "INSERT",
        "DELETE",
        "DROP",
        "ALTER",
        "CREATE",
        "TRUNCATE",
        "COPY",
        "ATTACH",
        "DETACH",
        "CALL",
        "PRAGMA",
        "UPDATE",
        "MERGE",
    }:
        raise PolicyDenied("DDL_OR_FORBIDDEN", f"{head} denied on read path")

    raise PolicyDenied("DDL_OR_FORBIDDEN", f"unsupported statement: {type(tree).__name__}")


def _check_select(tree: exp.Select) -> None:
    _check_tables(tree)
    _deny_semi_additive(tree)


def _visible_ctes(node: exp.Expression) -> set[str]:
    """CTE names in scope for `node`: those defined by a WITH on one of its ancestors."""
    names: set[str] = set()
    parent = node.parent
    while parent is not None:
        with_ = parent.args.get("with_")
        if isinstance(with_, exp.With):
            names |= {cte.alias_or_name.lower() for cte in with_.expressions}
        parent = parent.parent
    return names


def _check_tables(tree: exp.Expression) -> None:
    """Reads may reference only `mart.<table>` or CTEs visible in the table's own scope."""
    for table in tree.find_all(exp.Table):
        ident = table.this
        if not isinstance(ident, exp.Identifier) or not _PLAIN_IDENT.match(ident.name):
            raise PolicyDenied(
                "DDL_OR_FORBIDDEN",
                f"table source {table.sql(dialect='duckdb')!r} denied — "
                f"only {MART_SCHEMA}.<table> (no table functions or file paths)",
            )
        name = ident.name.lower()
        db = table.text("db").lower()
        if table.text("catalog"):
            raise PolicyDenied("DDL_OR_FORBIDDEN", f"catalog-qualified table {table.sql()} denied")
        if db == MART_SCHEMA:
            continue
        if not db and name in _visible_ctes(table):
            continue
        raise PolicyDenied(
            "DDL_OR_FORBIDDEN",
            f"table {table.sql(dialect='duckdb')} denied — qualify tables as {MART_SCHEMA}.<name>",
        )


def validate_sql_fragment(fragment: str) -> str:
    """A glossary `sql_fragment` must be one scalar/aggregate expression over bare columns.

    No tables, subqueries, statements, or `SUM(on_hand_qty)`; returns the normalized expression.
    """
    try:
        tree = sqlglot.parse_one(f"SELECT {fragment}", read="duckdb")
    except sqlglot.errors.ParseError as exc:
        raise PolicyDenied("GLOSSARY_INVALID", f"sql_fragment does not parse: {exc}") from exc
    if not isinstance(tree, exp.Select) or len(tree.expressions) != 1:
        raise PolicyDenied("GLOSSARY_INVALID", "sql_fragment must be a single expression")
    if any(v for k, v in tree.args.items() if k != "expressions"):
        raise PolicyDenied("GLOSSARY_INVALID", "sql_fragment cannot carry FROM/WHERE/GROUP/LIMIT")
    expr = tree.expressions[0]
    if isinstance(expr, exp.Alias) or any(
        True for _ in expr.find_all(exp.Table, exp.Query, exp.Star, exp.Placeholder)
    ):
        raise PolicyDenied("GLOSSARY_INVALID", "sql_fragment cannot reference tables or subqueries")
    if any(col.table for col in expr.find_all(exp.Column)):
        raise PolicyDenied("GLOSSARY_INVALID", "sql_fragment columns must be unqualified")
    try:
        _deny_semi_additive(tree)
    except PolicyDenied as exc:
        raise PolicyDenied("GLOSSARY_INVALID", str(exc)) from exc
    return expr.sql(dialect="duckdb")


def mart_tables(sql: str) -> set[str]:
    """Short names of every `mart.<table>` the (already policy-checked) statement reads."""
    body = sql.strip()
    if body[:8].upper() == "EXPLAIN ":
        body = body[8:]
    trees = sqlglot.parse(body, read="duckdb")
    return {
        t.name.lower()
        for tree in trees
        if tree is not None
        for t in tree.find_all(exp.Table)
        if t.text("db").lower() == MART_SCHEMA
    }


def _references(node: exp.Expression, names: set[str]) -> bool:
    return any(col.name.lower() in names for col in node.find_all(exp.Column))


def _semi_additive_names(tree: exp.Expression) -> set[str]:
    """Inventory columns plus every alias derived from them (CTEs, subqueries, RENAME)."""
    tainted = set(_SEMI_ADDITIVE_COLUMNS)
    changed = True
    while changed:
        changed = False
        for alias in tree.find_all(exp.Alias):
            name = alias.alias.lower()
            if name and name not in tainted and _references(alias.this, tainted):
                tainted.add(name)
                changed = True
        for table_alias in tree.find_all(exp.TableAlias):
            source = table_alias.parent
            columns = [c.name.lower() for c in table_alias.columns]
            if not columns or source is None:
                continue
            query = source.this
            # Positional renames over a base table or `SELECT *` can hide on_hand_qty; taint them all.
            opaque = isinstance(source, exp.Table) or (
                isinstance(query, exp.Query) and any(isinstance(s, exp.Star) for s in query.selects)
            )
            if opaque or (
                isinstance(query, exp.Query) and any(_references(sel, tainted) for sel in query.selects)
            ):
                new = set(columns) - tainted
                if new:
                    tainted |= new
                    changed = True
    return tainted


def _is_sum(node: exp.Expression) -> bool:
    if isinstance(node, (exp.Sum, exp.ArraySum)):
        return True
    return isinstance(node, exp.Anonymous) and node.name.lower() in _SUM_ALIASES


def _deny_semi_additive(tree: exp.Expression) -> None:
    tainted = _semi_additive_names(tree)
    for node in tree.find_all(exp.Sum, exp.ArraySum, exp.Anonymous):
        if not _is_sum(node):
            continue
        dynamic = any(True for _ in node.find_all(exp.Columns, exp.Star))
        if dynamic or _references(node, tainted):
            raise PolicyDenied(
                "SEMI_ADDITIVE_SUM",
                "SUM(on_hand_qty) denied — inventory is semi-additive; use AVG at a single inv_date",
            )


def _ensure_limit(select: exp.Select) -> exp.Select:
    """Top-level LIMIT: keep an int literal <= READ_MAX_ROWS, otherwise replace it with the cap."""
    cap = _read_max_rows()
    limit = select.args.get("limit")
    if isinstance(limit, exp.Limit) and not limit.args.get("limit_options"):
        value = limit.expression
        if isinstance(value, exp.Literal) and not value.is_string:
            try:
                if 0 <= int(value.this) <= cap:
                    return select
            except ValueError:
                pass
    select.set("limit", None)
    return select.limit(cap)


def _schema_types(schema: dict[str, dict[str, str]]) -> dict[str, dict[str, dict[str, str]]]:
    # Only column names matter for qualification; types are left opaque.
    return {MART_SCHEMA: {t: {c: "VARCHAR" for c in cols} for t, cols in schema.items()}}


def validate_against_schema(sql: str, schema: dict[str, dict[str, str]]) -> None:
    """Qualify every table and column against the live catalog (WB-AG-03). Fail closed."""
    from sqlglot.errors import OptimizeError, SqlglotError
    from sqlglot.optimizer.qualify import qualify
    from sqlglot.schema import MappingSchema

    tree = parse_statements(sql)[0]
    if isinstance(tree, exp.Command) or not isinstance(tree, exp.Query):
        raise PolicyDenied("SQL_VALIDATE_ERROR", "only a SELECT can be validated")
    known = {t.lower() for t in schema}
    for table in tree.find_all(exp.Table):
        if table.text("db").lower() == MART_SCHEMA and table.name.lower() not in known:
            raise PolicyDenied("SQL_VALIDATE_ERROR", f"unknown table {MART_SCHEMA}.{table.name}")
    try:
        qualify(
            tree,
            schema=MappingSchema(_schema_types(schema), dialect="duckdb"),
            dialect="duckdb",
            validate_qualify_columns=True,
        )
    except (OptimizeError, SqlglotError, KeyError, ValueError) as exc:
        raise PolicyDenied("SQL_VALIDATE_ERROR", str(exc)) from exc
