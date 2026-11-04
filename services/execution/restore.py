"""Undo of an audited write — snapshot rollback when nothing moved since, else an inverse keyed UPDATE.

The inverse plan is built only from audited columns (`row_keys`) and is guarded by the
audited after-values in its WHERE. It bypasses `check_write` transitions on purpose
(approved→draft is not allow-listed); the restore confirm token is what authorizes it.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

from services.execution.duckdb_exec import (
    DryRun,
    WriteConflict,
    WriteResult,
    apply_write_plan,
    dry_run_write,
    rollback_table,
)
from services.policy.sql_policy import PolicyDenied
from services.policy.write_policy import WritePlan, keyed_plan


@dataclass
class RestorePlan:
    audit_id: str
    mode: str  # rollback | inverse
    table_name: str
    inverse: WritePlan
    dry: DryRun
    write_before_snapshot_id: str | None
    write_after_snapshot_id: str | None
    preview_hash: str
    key_column: str
    rows: list[dict[str, Any]]  # restore effect: before = audited after, after = audited before

    @property
    def sql_text(self) -> str:
        if self.mode == "rollback":
            return (
                f"ROLLBACK mart.{self.table_name} TO SNAPSHOT {self.write_before_snapshot_id}"
                f" -- equivalent to: {self.inverse.sql}"
            )
        return self.inverse.sql

    @property
    def nl(self) -> str:
        how = (
            f"roll mart.{self.table_name} back to snapshot {self.write_before_snapshot_id}"
            if self.mode == "rollback"
            else f"apply an inverse keyed UPDATE on mart.{self.table_name} (later writes are kept)"
        )
        changes = "; ".join(
            f"{self.key_column}={r['key']}: "
            + ", ".join(f"{c} {r['before'][c]!r}→{r['after'][c]!r}" for c in r["after"])
            for r in self.rows
        )
        return f"Undo write {self.audit_id}: {how}. {changes}."


def restore_preview_hash(mode: str, audit_id: str, write_hash: str) -> str:
    return hashlib.sha256(f"restore\n{mode}\n{audit_id}\n{write_hash}".encode()).hexdigest()


def plan_restore(write_audit: dict[str, Any]) -> RestorePlan:
    """Pick rollback vs inverse for a write audit row and dry-run the inverse on the current table."""
    if write_audit.get("kind") != "write":
        raise PolicyDenied("RESTORE_DENIED", "only a write audit can be restored")
    row_keys = write_audit.get("row_keys") or {}
    key_column = row_keys.get("key_column") if isinstance(row_keys, dict) else None
    rows = row_keys.get("rows") if isinstance(row_keys, dict) else None
    if not key_column or not isinstance(rows, list) or len(rows) != 1:
        raise PolicyDenied("RESTORE_DENIED", "audit has no single keyed row to restore")
    row = rows[0]
    if not isinstance(row.get("before"), dict) or not row.get("after"):
        raise PolicyDenied("RESTORE_DENIED", "audit row_keys lacks before/after values")

    audit_id = str(write_audit["audit_id"])
    table_name = str(write_audit["table_name"])
    inverse = keyed_plan(
        table_name=table_name,
        key_column=key_column,
        key_value=row["key"],
        filters=row["after"],
        assignments=row["before"],
    )
    dry = dry_run_write(inverse)
    if dry.count != 1:
        raise WriteConflict(
            "WRITE_CONFLICT",
            f"{key_column}={row['key']} no longer holds the audited values (matched {dry.count})",
        )
    after_id = write_audit.get("after_snapshot_id")
    mode = "rollback" if after_id and dry.snapshot_id == str(after_id) else "inverse"
    return RestorePlan(
        audit_id=audit_id,
        mode=mode,
        table_name=table_name,
        inverse=inverse,
        dry=dry,
        write_before_snapshot_id=write_audit.get("before_snapshot_id"),
        write_after_snapshot_id=after_id,
        preview_hash=restore_preview_hash(mode, audit_id, dry.preview_hash),
        key_column=key_column,
        rows=[{"key": row["key"], "before": dict(row["after"]), "after": dict(row["before"])}],
    )


def apply_restore(plan: RestorePlan) -> WriteResult:
    if plan.mode == "rollback":
        if not plan.write_before_snapshot_id:
            raise PolicyDenied("RESTORE_DENIED", "audit has no before_snapshot_id")
        new_id = rollback_table(
            plan.table_name,
            plan.write_before_snapshot_id,
            expected_current=plan.write_after_snapshot_id,
        )
        result = WriteResult(
            rowcount=len(plan.rows),
            before_snapshot_id=plan.dry.snapshot_id,
            after_snapshot_id=new_id,
            table_name=plan.table_name,
            sql=plan.sql_text,
            duration_ms=0,
            row_keys={"key_column": plan.key_column, "rows": plan.rows},
        )
    else:
        result = apply_write_plan(plan.inverse, expected_preview_hash=plan.dry.preview_hash)
    result.row_keys = {**result.row_keys, "restores_audit_id": plan.audit_id, "mode": plan.mode}
    return result
