"""Write policy — allow-list + keyed UPDATE decided on the sqlglot AST (Phase 3).

The executor applies exactly ``WritePlan.filters`` and ``WritePlan.assignments``,
so the policy decision and the rows written cannot diverge.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from sqlglot import exp

from services.policy.sql_policy import MART_SCHEMA, PolicyDenied, parse_statements


@dataclass
class WritePlan:
    sql: str
    table_name: str
    set_columns: list[str]
    key_column: str | None
    key_value: Any
    status_from: str | None
    status_to: str | None
    filters: dict[str, Any] = field(default_factory=dict)
    assignments: dict[str, Any] = field(default_factory=dict)


_ALLOWED_UPDATE_ARGS = frozenset({"this", "expressions", "where"})
_ALLOWED_TABLE_ARGS = frozenset({"this", "db"})
_PLAIN_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _deny(message: str) -> PolicyDenied:
    return PolicyDenied("WRITE_DENIED", message)


def _transition(row: dict[str, Any]) -> tuple[str | None, str | None]:
    """(from, to) for a column — Postgres rows nest it in allowed_values; seed sidecars are flat."""
    values = row.get("allowed_values") or {}
    return (
        values.get("from", row.get("allowed_from")),
        values.get("to", row.get("allowed_to")),
    )


def _key_column(rows: list[dict[str, Any]]) -> str | None:
    for row in rows:
        values = row.get("allowed_values") or {}
        key = values.get("key_column") or row.get("key_column")
        if key:
            return str(key).lower()
    return None


def _target_table(tree: exp.Update) -> str:
    table = tree.this
    if not isinstance(table, exp.Table) or not isinstance(table.this, exp.Identifier):
        raise _deny("UPDATE target must be a plain table")
    extra = sorted(k for k, v in table.args.items() if v and k not in _ALLOWED_TABLE_ARGS)
    if extra or not _PLAIN_IDENT.match(table.name):
        raise _deny(f"UPDATE target {table.sql(dialect='duckdb')} denied ({', '.join(extra) or 'name'})")
    if table.text("db").lower() not in ("", MART_SCHEMA):
        raise _deny(f"UPDATE target schema must be {MART_SCHEMA}")
    return table.name.lower()


def _column_name(node: exp.Expression, table_name: str) -> str | None:
    if not isinstance(node, exp.Column) or node.text("catalog"):
        return None
    if node.text("db").lower() not in ("", MART_SCHEMA):
        return None
    if node.table and node.table.lower() != table_name:
        return None
    return node.name.lower()


def _conjuncts(node: exp.Expression) -> list[exp.Expression]:
    if isinstance(node, exp.Paren):
        return _conjuncts(node.this)
    if isinstance(node, exp.And):
        return _conjuncts(node.this) + _conjuncts(node.expression)
    return [node]


def keyed_plan(
    *,
    table_name: str,
    key_column: str,
    key_value: Any,
    filters: dict[str, Any],
    assignments: dict[str, Any],
) -> WritePlan:
    """Build a single-key plan directly (restore inverse path — bypasses `check_write` on purpose)."""
    all_filters = {key_column: key_value, **{c: v for c, v in filters.items() if c != key_column}}
    update = exp.Update(
        this=exp.table_(table_name, db=MART_SCHEMA),
        expressions=[
            exp.EQ(this=exp.column(col), expression=_literal(val)) for col, val in assignments.items()
        ],
        where=exp.Where(this=where_expression(all_filters)),
    )
    return WritePlan(
        sql=update.sql(dialect="duckdb"),
        table_name=table_name,
        set_columns=list(assignments),
        key_column=key_column,
        key_value=key_value,
        status_from=all_filters.get("status"),
        status_to=assignments.get("status"),
        filters=all_filters,
        assignments=dict(assignments),
    )


def _literal(value: Any) -> exp.Expression:
    return exp.null() if value is None else exp.convert(value)


def where_expression(filters: dict[str, Any]) -> exp.Expression:
    """AND of `col = literal` (or `col IS NULL`) — the authoritative WHERE of a plan."""
    conds = [
        exp.column(col).is_(exp.null()) if val is None else exp.column(col).eq(_literal(val))
        for col, val in filters.items()
    ]
    if not conds:
        raise _deny("plan has no filters")
    return exp.and_(*conds)


def check_write(
    sql: str,
    *,
    allow_list: list[dict[str, Any]],
    tenant_id: str = "demo",
) -> WritePlan:
    tree = parse_statements(sql)[0]
    if not isinstance(tree, exp.Update):
        raise _deny("only UPDATE supported in POC write path")
    extra = sorted(k for k, v in tree.args.items() if v and k not in _ALLOWED_UPDATE_ARGS)
    if extra:
        raise _deny(f"UPDATE clauses not allowed: {', '.join(extra)}")

    table_name = _target_table(tree)
    allowed = {
        str(r["column_name"]).lower(): r
        for r in allow_list
        if r.get("tenant_id", tenant_id) == tenant_id
        and str(r["table_name"]).lower() == table_name
    }
    if not allowed:
        raise _deny(f"table {table_name} not on write_allow_list")

    assignments: dict[str, Any] = {}
    for item in tree.expressions:
        col = _column_name(item.this, table_name) if isinstance(item, exp.EQ) else None
        value = item.expression if isinstance(item, exp.EQ) else None
        if col is None or not isinstance(value, exp.Literal) or not value.is_string:
            raise _deny("SET must assign a string literal to a column")
        if col in assignments:
            raise _deny(f"column {col} assigned twice")
        if col not in allowed:
            raise _deny(f"column {table_name}.{col} not on write_allow_list")
        assignments[col] = value.this
    if not assignments:
        raise _deny("UPDATE has no SET columns")

    where = tree.args.get("where")
    if where is None:
        raise _deny("UPDATE without WHERE is denied")
    filters: dict[str, exp.Literal] = {}
    for cond in _conjuncts(where.this):
        if not isinstance(cond, exp.EQ):
            raise _deny("WHERE must be AND-ed `column = literal` equalities only")
        left, right = cond.this, cond.expression
        if isinstance(left, exp.Literal):
            left, right = right, left
        col = _column_name(left, table_name)
        if col is None or not isinstance(right, exp.Literal):
            raise _deny("WHERE must be AND-ed `column = literal` equalities only")
        if col in filters:
            raise _deny(f"WHERE repeats column {col}")
        filters[col] = right

    key = _key_column(list(allowed.values()))
    if key is None:
        raise _deny(f"no key column configured for {table_name}")
    key_lit = filters.get(key)
    if key_lit is None or key_lit.is_string:
        raise _deny(f"{table_name} UPDATE requires {key} = <integer literal>")
    try:
        key_value = int(key_lit.this)
    except ValueError as exc:
        raise _deny(f"{key} must be an integer literal") from exc

    transitions = {col: _transition(row) for col, row in allowed.items()}
    filterable = {key} | {col for col, (src, _) in transitions.items() if src is not None}
    unknown = sorted(set(filters) - filterable)
    if unknown:
        raise _deny(f"WHERE may filter only on {sorted(filterable)}; got {unknown}")
    filter_values: dict[str, Any] = {key: key_value}
    for col, lit in filters.items():
        if col == key:
            continue
        if not lit.is_string:
            raise _deny(f"{col} filter must be a string literal")
        filter_values[col] = lit.this

    for col, value in assignments.items():
        src, dst = transitions[col]
        if dst is not None and value != dst:
            raise _deny(f"{col} may only be set to {dst!r}")
        if src is not None and filter_values.get(col) != src:
            raise _deny(f"{col} transition allowed only {src}→{dst} with WHERE {col} = '{src}'")

    return WritePlan(
        sql=tree.sql(dialect="duckdb"),
        table_name=table_name,
        set_columns=list(assignments),
        key_column=key,
        key_value=key_value,
        status_from=filter_values.get("status"),
        status_to=assignments.get("status"),
        filters=filter_values,
        assignments=assignments,
    )
