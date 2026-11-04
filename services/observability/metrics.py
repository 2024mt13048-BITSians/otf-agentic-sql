"""In-process counters + stage timings from the LLD Observability table (Prometheus text).

Single-process POC (`UVICORN_WORKERS=1`): values reset on restart and are not shared
across workers. Labels never carry SQL, rows, or tokens.
"""

from __future__ import annotations

import json
import logging
import threading
from collections import defaultdict
from typing import Any

_LOCK = threading.Lock()
_COUNTERS: dict[tuple[str, tuple[tuple[str, str], ...]], float] = defaultdict(float)
_SUMS: dict[tuple[str, tuple[tuple[str, str], ...]], list[float]] = defaultdict(lambda: [0.0, 0.0])
_GAUGES: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}

HELP = {
    "otf_turn_stage_seconds": "Seconds spent per agent turn stage",
    "otf_sql_outcome_total": "SQL proposals/reads by outcome",
    "otf_write_total": "Write and restore confirmations by result",
    "otf_ollama_up": "1 when the Ollama endpoint answered the last health probe",
    "otf_catalog_invalidations_total": "Session working sets reset by a catalog schema change",
}

event_log = logging.getLogger("otf.events")


def _key(name: str, labels: dict[str, Any]) -> tuple[str, tuple[tuple[str, str], ...]]:
    return name, tuple(sorted((k, str(v)) for k, v in labels.items()))


def inc(name: str, value: float = 1.0, **labels: Any) -> None:
    with _LOCK:
        _COUNTERS[_key(name, labels)] += value


def observe(name: str, seconds: float, **labels: Any) -> None:
    with _LOCK:
        agg = _SUMS[_key(name, labels)]
        agg[0] += seconds
        agg[1] += 1


def set_gauge(name: str, value: float, **labels: Any) -> None:
    with _LOCK:
        _GAUGES[_key(name, labels)] = value


def sql_outcome(result: dict[str, Any]) -> str:
    """ok | clarify | policy_deny | timeout for a propose_sql / execute_read tool result."""
    if "clarify" in result:
        return "clarify"
    code = result.get("error")
    if not code:
        return "ok"
    return "timeout" if code == "EXEC_TIMEOUT" else "policy_deny"


def log_event(event: str, **fields: Any) -> None:
    """One JSON line per event: ids, codes, durations — never SQL text, rows, or tokens."""
    event_log.info(json.dumps({"event": event, **fields}, default=str, sort_keys=True))


def snapshot() -> dict[str, Any]:
    with _LOCK:
        return {
            "counters": {f"{n}{dict(l)}": v for (n, l), v in _COUNTERS.items()},
            "timings": {f"{n}{dict(l)}": {"sum": s, "count": c} for (n, l), (s, c) in _SUMS.items()},
            "gauges": {f"{n}{dict(l)}": v for (n, l), v in _GAUGES.items()},
        }


def _labels(labels: tuple[tuple[str, str], ...]) -> str:
    if not labels:
        return ""
    body = ",".join(f'{k}="{v.replace(chr(34), "")}"' for k, v in labels)
    return "{" + body + "}"


def render() -> str:
    lines: list[str] = []
    with _LOCK:
        counters, sums, gauges = dict(_COUNTERS), dict(_SUMS), dict(_GAUGES)
    seen: set[str] = set()

    def header(name: str, kind: str) -> None:
        if name not in seen:
            seen.add(name)
            lines.append(f"# HELP {name} {HELP.get(name, name)}")
            lines.append(f"# TYPE {name} {kind}")

    for (name, labels), value in sorted(counters.items()):
        header(name, "counter")
        lines.append(f"{name}{_labels(labels)} {value:g}")
    for (name, labels), (total, count) in sorted(sums.items()):
        header(name, "summary")
        lines.append(f"{name}_sum{_labels(labels)} {total:.6f}")
        lines.append(f"{name}_count{_labels(labels)} {count:g}")
    for (name, labels), value in sorted(gauges.items()):
        header(name, "gauge")
        lines.append(f"{name}{_labels(labels)} {value:g}")
    return "\n".join(lines) + "\n"


def reset() -> None:
    with _LOCK:
        _COUNTERS.clear()
        _SUMS.clear()
        _GAUGES.clear()
