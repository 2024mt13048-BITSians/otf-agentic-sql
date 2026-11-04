"""DuckDB + Iceberg execution — policy-gated read / explain / write / rollback."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import duckdb
import pyarrow as pa

from services.catalog.iceberg_catalog import load_catalog, snapshots
from services.execution.duckdb_mart import connect_mart, connect_table
from services.policy.limits import read_timeout_sec, write_max_rows
from services.policy.sql_policy import PolicyDenied, check_read_or_explain, mart_tables
from services.policy.write_policy import WritePlan, check_write, where_expression

# Iceberg overwrite/rollback is read-modify-commit on one table pointer; serialize it per process.
WRITE_LOCK = threading.RLock()


@dataclass
class ReadResult:
    columns: list[str]
    rows: list[tuple[Any, ...]]
    sql: str
    duration_ms: int
    explain: str | None = None


@dataclass
class WriteResult:
    rowcount: int
    before_snapshot_id: str | None
    after_snapshot_id: str | None
    table_name: str
    sql: str
    duration_ms: int
    row_keys: dict[str, Any] = field(default_factory=dict)


def _run_with_timeout(
    con: duckdb.DuckDBPyConnection, sql: str
) -> tuple[list[str], list[tuple[Any, ...]]]:
    """Execute + fetch, interrupting the connection after READ_TIMEOUT_SEC."""
    timeout = read_timeout_sec()
    timer = threading.Timer(timeout, con.interrupt)
    timer.daemon = True
    timer.start()
    try:
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description]
        return cols, cur.fetchall()
    except duckdb.InterruptException as exc:
        raise PolicyDenied(
            "EXEC_TIMEOUT",
            f"query exceeded READ_TIMEOUT_SEC={timeout}s — add a date or partition predicate",
        ) from exc
    finally:
        timer.cancel()
        # Join so the timer thread drops its reference to `con` here; letting DuckDB
        # destroy a connection with registered Arrow views on that thread aborts the process.
        timer.join()


def execute_read(sql: str) -> ReadResult:
    t0 = time.perf_counter()
    policy = check_read_or_explain(sql)
    con = connect_mart(mart_tables(policy.sql))
    try:
        if policy.kind == "explain":
            _, plan = _run_with_timeout(con, policy.sql)
            duration = int((time.perf_counter() - t0) * 1000)
            text = "\n".join(str(r[0]) if len(r) == 1 else str(r) for r in plan)
            return ReadResult(
                columns=["explain"],
                rows=[(text,)],
                sql=policy.sql,
                duration_ms=duration,
                explain=text,
            )

        cols, rows = _run_with_timeout(con, policy.sql)
    finally:
        con.close()
    duration = int((time.perf_counter() - t0) * 1000)
    return ReadResult(columns=cols, rows=rows, sql=policy.sql, duration_ms=duration)


@dataclass
class DryRun:
    """What a write plan would touch right now: count + ordered pre-image + bound hash."""

    count: int
    columns: list[str]
    rows: list[dict[str, Any]]
    preimage_hash: str
    preview_hash: str
    snapshot_id: str | None


class WriteConflict(Exception):
    """The table no longer matches the preview — map to HTTP 409."""

    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(f"{code}: {message}")


def preimage_hash(rows: list[dict[str, Any]]) -> str:
    canonical = json.dumps(rows, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def write_preview_hash(plan_sql: str, pre_hash: str) -> str:
    return hashlib.sha256(f"{plan_sql}\n{pre_hash}".encode()).hexdigest()


def _full_name(table_name: str) -> str:
    return table_name if table_name.startswith("mart.") else f"mart.{table_name}"


def _snapshot_arrow(table: Any) -> tuple[str | None, pa.Table]:
    snap = table.current_snapshot()
    if snap is None:
        return None, table.scan().to_arrow()
    return str(snap.snapshot_id), table.scan(snapshot_id=snap.snapshot_id).to_arrow()


def _dry_run_on(arrow: pa.Table, plan: WritePlan, snapshot_id: str | None) -> DryRun:
    missing = sorted((set(plan.filters) | set(plan.assignments)) - set(arrow.column_names))
    if missing:
        raise PolicyDenied("WRITE_DENIED", f"columns not in mart.{plan.table_name}: {missing}")
    key = plan.key_column or next(iter(plan.filters))
    where = where_expression(plan.filters).sql(dialect="duckdb")
    con = connect_table(plan.table_name, arrow)
    try:
        _, count_rows = _run_with_timeout(
            con, f"SELECT COUNT(*) FROM mart.{plan.table_name} WHERE {where}"
        )
        cols, rows = _run_with_timeout(
            con, f"SELECT * FROM mart.{plan.table_name} WHERE {where} ORDER BY {key}"
        )
    finally:
        con.close()
    pre = [dict(zip(cols, row, strict=True)) for row in rows]
    pre_hash = preimage_hash(pre)
    return DryRun(
        count=int(count_rows[0][0]),
        columns=cols,
        rows=pre,
        preimage_hash=pre_hash,
        preview_hash=write_preview_hash(plan.sql, pre_hash),
        snapshot_id=snapshot_id,
    )


def dry_run_write(plan: WritePlan) -> DryRun:
    """`SELECT COUNT(*)` + pre-image under the plan's WHERE on the table's current snapshot."""
    table = load_catalog().load_table(_full_name(plan.table_name))
    snapshot_id, arrow = _snapshot_arrow(table)
    return _dry_run_on(arrow, plan, snapshot_id)


def apply_write_plan(plan: WritePlan, *, expected_preview_hash: str | None) -> WriteResult:
    """Re-run the dry run on the exact scan being overwritten, then apply `plan` to it."""
    with WRITE_LOCK:
        return _apply_write_plan(plan, expected_preview_hash=expected_preview_hash)


def _apply_write_plan(plan: WritePlan, *, expected_preview_hash: str | None) -> WriteResult:
    t0 = time.perf_counter()
    full_name = _full_name(plan.table_name)
    cat = load_catalog()
    table = cat.load_table(full_name)
    before_id, arrow = _snapshot_arrow(table)
    dry = _dry_run_on(arrow, plan, before_id)
    if dry.count == 0:
        raise WriteConflict("WRITE_CONFLICT", "no row matches the write any more — preview again")
    if dry.count > write_max_rows():
        raise PolicyDenied("WRITE_DENIED", f"rowcount {dry.count} exceeds WRITE_MAX_ROWS")
    if expected_preview_hash is not None and dry.preview_hash != expected_preview_hash:
        raise WriteConflict("STALE_PREVIEW", "rows changed since the preview — preview again")

    rows = arrow.to_pylist()
    changed: list[dict[str, Any]] = []
    for row in rows:
        if any(row.get(col) != value for col, value in plan.filters.items()):
            continue
        before_vals = {col: row.get(col) for col in plan.assignments}
        row.update(plan.assignments)
        changed.append(
            {
                "key": row.get(plan.key_column) if plan.key_column else None,
                "before": before_vals,
                "after": dict(plan.assignments),
            }
        )
    if len(changed) != dry.count:
        raise WriteConflict(
            "WRITE_CONFLICT", f"applied rowcount {len(changed)} != dry-run count {dry.count}"
        )

    table.overwrite(pa.Table.from_pylist(rows, schema=arrow.schema))
    after = cat.load_table(full_name).current_snapshot()
    duration = int((time.perf_counter() - t0) * 1000)
    return WriteResult(
        rowcount=len(changed),
        before_snapshot_id=before_id,
        after_snapshot_id=str(after.snapshot_id) if after else None,
        table_name=plan.table_name,
        sql=plan.sql,
        duration_ms=duration,
        row_keys={"key_column": plan.key_column, "rows": changed},
    )


def execute_write(
    sql: str,
    *,
    allow_list: list[dict[str, Any]],
    tenant_id: str = "demo",
    expected_preview_hash: str | None = None,
) -> WriteResult:
    """Apply an allow-listed UPDATE to Iceberg exactly as the write policy parsed it.

    `/confirm` always passes the token's `expected_preview_hash`; None skips only that check.
    """
    plan = check_write(sql, allow_list=allow_list, tenant_id=tenant_id)
    return apply_write_plan(plan, expected_preview_hash=expected_preview_hash)


def current_snapshot_id(table_name: str) -> str | None:
    snap = load_catalog().load_table(_full_name(table_name)).current_snapshot()
    return str(snap.snapshot_id) if snap else None


def rollback_table(
    table_name: str, before_snapshot_id: str, *, expected_current: str | None = None
) -> str:
    """Roll the table pointer back to before_snapshot_id (only from `expected_current`, if given)."""
    with WRITE_LOCK:
        return _rollback_table(table_name, before_snapshot_id, expected_current=expected_current)


def _rollback_table(
    table_name: str, before_snapshot_id: str, *, expected_current: str | None
) -> str:
    full = _full_name(table_name)
    cat = load_catalog()
    table = cat.load_table(full)
    snap_id = int(before_snapshot_id)
    ids = {s["snapshot_id"] for s in snapshots(full)}
    if snap_id not in ids:
        raise PolicyDenied("RESTORE_DENIED", f"unknown snapshot {before_snapshot_id}")
    if expected_current is not None:
        cur = table.current_snapshot()
        cur_id = str(cur.snapshot_id) if cur else None
        if cur_id != str(expected_current):
            raise WriteConflict(
                "STALE_PREVIEW", f"{full} moved to snapshot {cur_id}; expected {expected_current}"
            )
    table.manage_snapshots().rollback_to_snapshot(snap_id).commit()
    cur = cat.load_table(full).current_snapshot()
    return str(cur.snapshot_id) if cur else before_snapshot_id


def execute_read_file(path: str) -> ReadResult:
    from pathlib import Path

    return execute_read(Path(path).read_text(encoding="utf-8"))
