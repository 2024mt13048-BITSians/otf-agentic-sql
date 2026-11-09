"""Bound agent tools — catalog, semantics, SQL, write propose, clarify."""

from __future__ import annotations

import datetime as dt
import decimal
import logging
import re
import uuid
from typing import Any, Callable

import sqlglot
from sqlglot import exp

from services.agent.llm.adapter import llm_identity
from services.catalog import iceberg_catalog as cat
from services.control_store import audit
from services.control_store.db import connect
from services.control_store.repo import list_allow_list, list_glossary, store_confirm_token
from services.execution.duckdb_exec import WriteConflict, dry_run_write, execute_read
from services.execution.restore import plan_restore
from services.policy.limits import read_max_rows, write_max_rows
from services.policy.sql_policy import (
    MART_SCHEMA,
    PolicyDenied,
    check_read_or_explain,
    validate_against_schema,
    validate_sql_fragment,
)
from services.policy.write_policy import check_write
from services.semantic.index import search_semantics

log = logging.getLogger(__name__)
READ_AUDIT_SQL_CAP = 8000

ToolFn = Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]


def tool_schemas() -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": "list_tables",
                "description": "List Iceberg mart tables",
                "parameters": {
                    "type": "object",
                    "properties": {"namespace": {"type": "string"}},
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "describe_table",
                "description": "Describe a mart table schema",
                "parameters": {
                    "type": "object",
                    "properties": {"name": {"type": "string"}},
                    "required": ["name"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "search_semantics",
                "description": "Search glossary and catalog cards",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "k": {"type": "integer"},
                    },
                    "required": ["query"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "propose_sql",
                "description": (
                    "Propose SELECT SQL (does not execute). Without `sql`, fills a glossary "
                    "template from the intent + session slots (metric margin|sales; group by "
                    "category|class|brand|region|store; fiscal or calendar year+quarter). "
                    "With `sql`, validates your SELECT against policy and the live catalog."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "intent": {"type": "string"},
                        "sql": {"type": "string"},
                    },
                    "required": ["intent"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "explain_sql",
                "description": "EXPLAIN a SELECT",
                "parameters": {
                    "type": "object",
                    "properties": {"sql": {"type": "string"}},
                    "required": ["sql"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "execute_read",
                "description": "Execute a validated SELECT against the mart",
                "parameters": {
                    "type": "object",
                    "properties": {"sql": {"type": "string"}},
                    "required": ["sql"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "propose_write",
                "description": (
                    "Preview a promotion change (approve a draft, or set owner) and issue a "
                    "confirm_token. Resolves the promo from promo_id or its name in the intent."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "intent": {"type": "string"},
                        "promo_id": {"type": "integer"},
                        "action": {"type": "string", "enum": ["approve", "set_owner"]},
                        "owner": {"type": "string"},
                    },
                    "required": ["intent"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "restore_write",
                "description": (
                    "Preview undoing an audited write (default: latest write in this session) "
                    "and issue a restore confirm_token. The user confirms in the UI."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {"audit_id": {"type": "string"}},
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "ask_user",
                "description": "Ask clarifying questions",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "questions": {
                            "type": "array",
                            "items": {"type": "object"},
                        }
                    },
                    "required": ["questions"],
                },
            },
        },
    ]


def _jsonable(value: Any) -> Any:
    if isinstance(value, (dt.date, dt.datetime, dt.time, uuid.UUID)):
        return str(value)
    if isinstance(value, decimal.Decimal):
        return float(value)
    return value


def _clarify(*questions: dict[str, Any]) -> dict[str, Any]:
    return {"clarify": {"questions": list(questions)}}


def _error(code: str, message: str) -> dict[str, Any]:
    return {"error": code, "message": message}


def _list_tables(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    ns = args.get("namespace") or "mart"
    return {"tables": cat.list_tables_dicts(ns)}


def _describe_table(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    return cat.describe_table(args["name"])


def _search(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    ws = ctx.get("working_set") or {}
    warm = ws.get("tables") or []
    hits = search_semantics(
        args["query"],
        tenant_id=ctx.get("tenant_id", "demo"),
        k=int(args.get("k") or 8),
        warm_tables=warm,
    )
    return {
        "hits": [
            {
                "kind": h["kind"],
                "text": h["body"],
                "score": float(h["score"] or 0),
                "table": h.get("ref"),
            }
            for h in hits
        ]
    }


# --- propose_sql: glossary-template slot filling or model SQL, always schema-qualified ---

_GROUPS: dict[str, tuple[str, list[str]]] = {
    # slot -> (join alias, select/group expressions)
    "category": ("i", ["i.category"]),
    "class": ("i", ["i.class"]),
    "brand": ("i", ["i.brand"]),
    "region": ("st", ["st.region"]),
    "store": ("st", ["st.store_id", "st.store_name"]),
}
_JOINS = {
    "i": "JOIN mart.dim_item i ON i.item_id = s.item_id",
    "st": "JOIN mart.dim_store st ON st.store_id = s.store_id",
}
_GROUP_WORDS = {
    "categor": "category",
    "class": "class",
    "brand": "brand",
    "region": "region",
    "store": "store",
}
_BY_GROUP = re.compile(r"\bby\s+(categor(?:y|ies)|class(?:es)?|brands?|regions?|stores?)\b")
_SAME_STORE = re.compile(r"\bsame[\s-]+stores?\b")
_REGION_NAMED = re.compile(r"\b([a-z]+)\s+region\b")
_REGION_WORDS = re.compile(
    r"\b(east|west|north|south|central|northeast|northwest|southeast|southwest|midwest)\b"
)
_REGION_VAGUE = frozenset({"my", "our", "this", "that", "the", "a", "one", "some"})
_REGION_NOT_FILTER = frozenset(
    {"by", "per", "each", "every", "which", "what", "all", "any", "same", "other", "and", "or",
     "store", "warehouse"}
)
_STORE_REGION = re.compile(r"\bstore\s+regions?\b")
AMBIGUOUS = "?"
# Asks the template (one metric, one grouping, one quarter) cannot express; the model writes SQL.
_BEYOND_TEMPLATE: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ranking", re.compile(r"\b(top|bottom)\s+\d+\b|\b(highest|lowest|most|least|best|worst|rank\w*)\b")),
    ("comparison", re.compile(
        r"%\s*change|\bpercent change\b|\bchange\b|\bgrowth\b|\bvs\.?\b|\bversus\b|\bcompared?\b|\byoy\b"
        r"|\byear over year\b|\bside by side\b|\bdifference\b|\bminus\b|\bshare\b")),
    ("other measure", re.compile(
        r"\bunits?\b|\bquantity\b|\bqty\b|\bhow many\b|\bnumber of\b|\bcount\b|\bdistinct\b"
        r"|\baverage\b|\bavg\b|\bcost\b|\bdiscount\b|\bnet sales\b")),
    ("time grain", re.compile(
        r"\b(monthly|weekly|daily|month|week|day|days)\b|\beach (fiscal )?(year|quarter)\b"
        r"|\bby (fiscal )?(year|quarter)\b|\bper year\b|\d{4}-\d{2}-\d{2}"
        r"|\b(january|february|march|april|may|june|july|august|september|october|november|december)\b")),
    ("other subject", re.compile(
        r"\bchannel|\bweb\b|\bonline\b|\bcustomer|\bsegment|\bpromo|\bmarkdown|\bholiday|\binventory"
        r"|\bon[\s-]hand\b|\bsupply\b|\bwarehouse|\bitems\b|\bskus?\b|\bopen(ed)?\b"
        r"|\breturn (rate|amount|qty|quantity|units|tickets)\b|\breturned\b|\btotal returns\b|\breturns by\b")),
)


_EXPLICIT_PERIOD = re.compile(
    r"\b(?:19|20)\d{2}\b|\b(?:each|every|all|per)\s+(?:fiscal\s+)?(?:years?|quarters?)\b"
    r"|\bin the data\b|\ball[- ]time\b"
)


def _item_values() -> frozenset[str]:
    """Category and brand names: the template cannot filter on them (only on region)."""
    values: set[str] = set()
    for col in ("category", "brand"):
        try:
            rows = execute_read(f"SELECT DISTINCT {col} FROM {MART_SCHEMA}.dim_item").rows
        except PolicyDenied:
            continue
        values.update(str(r[0]).lower() for r in rows if r[0])
    return frozenset(values)


def beyond_template(text: str) -> str | None:
    """Why the margin/sales template cannot answer `text` (None when it can)."""
    lower = text.lower()
    why = next((why for why, pattern in _BEYOND_TEMPLATE if pattern.search(lower)), None)
    if why is None and any(re.search(rf"\b{re.escape(v)}\b", lower) for v in _item_values()):
        why = "an item filter"
    return why


def _region_filter(text: str) -> tuple[str | None, tuple[int, int] | None]:
    """(region, span) for a region the user filters on; AMBIGUOUS for "my region" and the like."""
    for m in _REGION_NAMED.finditer(text):
        word = m.group(1)
        before = text[: m.start()].split()
        prev = before[-1] if before else ""
        if word in _REGION_NOT_FILTER or (word in _REGION_VAGUE and prev in _REGION_NOT_FILTER):
            continue
        return (AMBIGUOUS if word in _REGION_VAGUE else word.capitalize()), m.span()
    m = _REGION_WORDS.search(text)
    return (m.group(1).capitalize(), m.span()) if m else (None, None)


def _group_slot(text: str) -> str | None:
    by = _BY_GROUP.search(text)
    if by:
        word = by.group(1)
        return next(slot for prefix, slot in _GROUP_WORDS.items() if word.startswith(prefix))
    if "categor" in text:
        return "category"
    for word, slot in (("class", "class"), ("brand", "brand"), ("region", "region"), ("store", "store")):
        if re.search(rf"\b{word}(?:es|s)?\b", text):
            return slot
    return None


def parse_slots(intent: str) -> dict[str, Any]:
    """Slots stated in this utterance only (merged over the session's slots by the caller)."""
    text = _STORE_REGION.sub("region", intent.lower())
    slots: dict[str, Any] = {}
    if "margin" in text:
        slots["metric"] = "margin"
    elif re.search(r"\b(sales|revenue)\b", text):
        slots["metric"] = "sales"
    region, span = _region_filter(text)
    if region:
        slots["region"] = region
        text = text[: span[0]] + " " + text[span[1] :]
    group = _group_slot(_SAME_STORE.sub(" ", text))
    if group:
        slots["group_by"] = group
    if "fiscal" in text or re.search(r"\bfy\s?\d{2,4}\b", text):
        slots["calendar"] = "fiscal"
    elif "calendar" in text:
        slots["calendar"] = "calendar"
    year = re.search(r"\b(?:fy\s?)?((?:19|20)\d{2})\b", text)
    if year:
        slots["year"] = int(year.group(1))
    quarter = re.search(
        r"\bq([1-4])\b|\bquarter\s*([1-4])\b|\b([1-4])(?:st|nd|rd|th)\s+quarter\b", text
    )
    if quarter:
        slots["quarter"] = int(next(g for g in quarter.groups() if g))
    return slots


def _glossary_fragment(tenant_id: str, term_id: str) -> str | None:
    with connect() as conn:
        for term in list_glossary(conn, tenant_id):
            if term["term_id"] == term_id:
                return term.get("sql_fragment")
    return None


def _on_sales(fragment: str) -> str:
    """Bind the glossary fragment's bare columns to the sales fact alias `s`."""
    tree = sqlglot.parse_one(fragment, read="duckdb")
    for col in tree.find_all(exp.Column):
        if not col.table:
            col.set("table", exp.to_identifier("s"))
    return tree.sql(dialect="duckdb")


def _template_sql(slots: dict[str, Any], tenant_id: str) -> tuple[str, list[str]]:
    if slots["metric"] == "margin":
        fragment = _glossary_fragment(tenant_id, "margin")
        if not fragment:
            raise PolicyDenied("UNSUPPORTED_INTENT", "glossary term `margin` has no sql_fragment")
        fragment = validate_sql_fragment(fragment)
        metric_sql, metric_name, order = _on_sales(fragment), "margin_pct", "ASC"
        metric_note = f"margin = glossary `margin` sql_fragment {fragment}"
    else:
        metric_sql, metric_name, order = "SUM(s.net_paid)", "sales", "DESC"
        metric_note = "sales = SUM(net_paid)"
    dims: list[str] = []
    joins = ["JOIN mart.dim_date d ON d.date_key = s.sale_date"]
    group = slots.get("group_by")
    if group:
        alias, dims = _GROUPS[group]
        joins.append(_JOINS[alias])
    region = slots.get("region")
    if region and _JOINS["st"] not in joins:
        joins.append(_JOINS["st"])
    year, quarter = int(slots["year"]), int(slots["quarter"])
    if slots["calendar"] == "fiscal":
        period = f"d.fiscal_year = {year} AND d.fiscal_quarter = {quarter}"
        period_note = f"period = fiscal Q{quarter} {year} (dim_date.fiscal_year / fiscal_quarter)"
    else:
        period = (
            f"EXTRACT(YEAR FROM d.cal_date) = {year} AND EXTRACT(QUARTER FROM d.cal_date) = {quarter}"
        )
        period_note = f"period = calendar Q{quarter} {year} (dim_date.cal_date)"
    if region:
        period += f" AND st.region = {exp.convert(region).sql()}"
    lines = [
        "SELECT " + ", ".join([*dims, f"{metric_sql} AS {metric_name}"]),
        "FROM mart.fact_store_sales s",
        *joins,
        f"WHERE {period}",
    ]
    if dims:
        lines.append("GROUP BY " + ", ".join(dims))
    lines += [f"ORDER BY {metric_name} {order}", f"LIMIT {read_max_rows()}"]
    notes = [metric_note, period_note] + ([f"grouped by {group}"] if group else [])
    if region:
        notes.append(f"region = {region} (dim_store.region)")
    return "\n".join(lines), notes


def _validated(sql: str) -> str:
    """Policy check + qualify every table/column against the live catalog. Returns normalized SQL."""
    policy = check_read_or_explain(sql)
    if policy.kind != "select":
        raise PolicyDenied("SQL_VALIDATE_ERROR", "propose_sql accepts a single SELECT only")
    validate_against_schema(policy.sql, cat.schema_map())
    return policy.sql


def _period_questions(slots: dict[str, Any]) -> list[dict[str, Any]]:
    questions: list[dict[str, Any]] = []
    if "calendar" not in slots:
        questions.append(
            {
                "id": "calendar",
                "prompt": "Fiscal or calendar quarter?",
                "choices": ["fiscal", "calendar"],
            }
        )
    if "year" not in slots or "quarter" not in slots:
        kind = slots.get("calendar", "fiscal")
        questions.append(
            {"id": "period", "prompt": f"Which {kind} year and quarter? (e.g. {kind} Q3 2001)"}
        )
    return questions


_WRITE_IT = "write the SELECT yourself and pass it as `sql` (schema-qualified mart.<table>)"


def _propose_sql(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    intent = args.get("intent") or ""
    user_text = ctx.get("user_text") or ""
    model_sql = (args.get("sql") or "").strip()
    try:
        if model_sql:
            sql = _validated(model_sql)
            return {"sql": sql, "notes": ["model-supplied SQL; policy + catalog schema validated"]}

        # The user's own words count too: models often drop the period or the ask from `intent`.
        asked = f"{user_text}\n{intent}"
        beyond = beyond_template(asked)
        if beyond:
            ask_first = "" if _EXPLICIT_PERIOD.search(asked) else (
                "; the user named no year or date — if the answer depends on a period or as-of date, "
                "call ask_user for it first"
            )
            return _error(
                "UNSUPPORTED_INTENT",
                f"the template covers margin or sales by one grouping in one quarter; this question "
                f"needs {beyond}: {_WRITE_IT}{ask_first}",
            )
        stated = {**parse_slots(intent), **parse_slots(user_text)}
        prior = (ctx.get("working_set") or {}).get("slots") or {}
        refinement: list[str] = []
        if _SAME_STORE.search(asked.lower()) or (not stated and not _complete(prior)):
            return _error(
                "UNSUPPORTED_INTENT",
                "no template matches; pass a SELECT as `sql` to validate it against the catalog",
            )
        if "year" in stated and "quarter" not in stated:
            return _error(
                "UNSUPPORTED_INTENT",
                f"the template covers one quarter and this question names a whole year: {_WRITE_IT}",
            )
        if not stated:
            refinement = ["kept the previous question's metric, period and grouping"]
            if "return" in intent.lower():
                refinement.append(
                    "returns are not netted: the metric uses fact_store_sales net_paid (and cost) only"
                )
        slots = {**prior, **stated}
        if "metric" not in slots:
            return _error("UNSUPPORTED_INTENT", "which metric? templates cover margin and sales")
        questions = _period_questions(slots)
        region_q = _region_question(slots)
        if region_q:
            slots.pop("region")
            questions.append(region_q)
        if questions:
            return {**_clarify(*questions), "slots": slots}
        template, notes = _template_sql(slots, ctx.get("tenant_id", "demo"))
        notes += refinement
        sql = _validated(template)
    except PolicyDenied as exc:
        return _error(exc.code, str(exc))
    return {"sql": sql, "notes": notes, "slots": slots, "assumptions": notes}


def _complete(slots: dict[str, Any]) -> bool:
    return all(k in slots for k in ("metric", "calendar", "year", "quarter"))


def _known_regions() -> list[str]:
    rows = execute_read(f"SELECT DISTINCT region FROM {MART_SCHEMA}.dim_store ORDER BY region").rows
    return [str(r[0]) for r in rows if r[0] is not None]


def _region_question(slots: dict[str, Any]) -> dict[str, Any] | None:
    region = slots.get("region")
    if not region:
        return None
    known = _known_regions()
    if region in known:
        return None
    prompt = (
        "Which region?"
        if region == AMBIGUOUS
        else f"There is no '{region}' region in dim_store. Which region did you mean?"
    )
    return {"id": "region", "prompt": prompt, "choices": known}


def _explain(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    try:
        r = execute_read("EXPLAIN " + args["sql"])
        return {"explain": r.explain or (r.rows[0][0] if r.rows else ""), "sql": r.sql}
    except PolicyDenied as exc:
        return {"error": exc.code, "message": str(exc)}


def _audit_read(ctx: dict[str, Any], sql: str, rowcount: int, duration_ms: int) -> None:
    llm_provider, llm_model = llm_identity()
    try:
        with connect() as conn:
            audit.write_audit(
                conn,
                tenant_id=ctx.get("tenant_id", "demo"),
                session_id=ctx.get("session_id"),
                principal=ctx.get("principal") or "unknown",
                kind="read",
                sql_text=sql[:READ_AUDIT_SQL_CAP],
                rowcount=rowcount,
                duration_ms=duration_ms,
                llm_provider=llm_provider,
                llm_model=llm_model,
            )
    except Exception:  # noqa: BLE001 — the read already ran; the mart stays the source of truth
        log.exception("AUDIT_LAG: read audit insert failed")


def _execute_read(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    try:
        policy = check_read_or_explain(args["sql"])
        if policy.kind == "select":
            validate_against_schema(policy.sql, cat.schema_map())
        r = execute_read(args["sql"])
    except PolicyDenied as exc:
        return {"error": exc.code, "message": str(exc)}
    _audit_read(ctx, r.sql, len(r.rows), r.duration_ms)
    return {
        "columns": r.columns,
        "rows": [[_jsonable(v) for v in row] for row in r.rows[:50]],
        "sql": r.sql,
        "rowcount": len(r.rows),
        "duration_ms": r.duration_ms,
    }


# --- propose_write: resolve the promo from the utterance, dry-run, bind the real hash ---

_PROMO_STOPWORDS = frozenset(
    {
        "approve", "approved", "approval", "the", "and", "for", "please", "promo", "promos",
        "promotion", "promotions", "markdown", "set", "owner", "change", "assign", "make",
        "this", "that", "draft", "can", "you", "our", "new", "with", "from",
    }
)
_PROMO_ID = re.compile(r"\bpromo(?:tion)?(?:_id|\s+id)?\s*(?:=|#|:)?\s*(\d+)\b")
_OWNER = re.compile(
    r"\b(?:owner\s+(?:to|=|as|is)|assign(?:\s+it)?\s+to|reassign(?:\s+it)?\s+to)\s+['\"]?([A-Za-z0-9_.-]+)",
    re.IGNORECASE,
)
_BULK = re.compile(r"\b(all|every|each|bulk|everything)\b")
_TRAILING_TO = re.compile(r"\bto\s+['\"]?([A-Za-z0-9_.-]+?)['\"]?\s*[.!?]?\s*$", re.IGNORECASE)


def _load_promos() -> list[dict[str, Any]]:
    table = cat.load_catalog().load_table(f"{MART_SCHEMA}.dim_promotion")
    return table.scan().to_arrow().to_pylist()


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2 or w.isdigit()}


def _choice(promo: dict[str, Any]) -> str:
    return f"{promo['promo_id']} — {promo['promo_name']} ({promo['status']})"


def resolve_promo(
    intent: str, promo_id: Any, promos: list[dict[str, Any]]
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """(promo, candidates). Explicit id, else unique exact name, else `promo N`, else token overlap."""
    by_id = {int(p["promo_id"]): p for p in promos}
    if promo_id is not None:
        return by_id.get(int(promo_id)), []
    lower = intent.lower()
    exact = [
        p
        for p in promos
        if p.get("promo_name") and re.search(rf"\b{re.escape(p['promo_name'].lower())}\b", lower)
    ]
    if len(exact) == 1:
        return exact[0], []
    numbered = _PROMO_ID.search(lower)
    if numbered and int(numbered.group(1)) in by_id:
        return by_id[int(numbered.group(1))], []
    pool = exact or promos
    words = _words(lower) - _PROMO_STOPWORDS
    scored = [(len(words & _words(p.get("promo_name") or "")), p) for p in pool]
    best = max((score for score, _ in scored), default=0)
    if best == 0:
        return None, []
    top = [p for score, p in scored if score == best]
    return (top[0], []) if len(top) == 1 else (None, top)


def _write_action(args: dict[str, Any], intent: str) -> tuple[str | None, str | None]:
    lower = intent.lower()
    owner = args.get("owner")
    if not owner:
        found = _OWNER.search(intent)
        owner = found.group(1) if found else None
    action = args.get("action")
    if not action:
        if owner or re.search(r"\b(owner|assign|reassign)\b", lower):
            action = "set_owner"
        elif "approv" in lower:
            action = "approve"
    if not owner and action == "set_owner":
        found = _TRAILING_TO.search(intent)
        owner = found.group(1) if found else None
    return action, owner


def _propose_write(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    intent = args.get("intent") or ""
    lower = intent.lower()
    action, owner = _write_action(args, intent)
    if action not in {"approve", "set_owner"}:
        return _error("UNSUPPORTED_INTENT", "promotion writes cover approve (draft→approved) or set owner")
    # promo_id 0 is the "no promotion" row of sales lines; models also send it as a placeholder.
    if args.get("promo_id") is not None and int(args["promo_id"]) <= 0:
        args = {**args, "promo_id": None}
    if args.get("promo_id") is None and _BULK.search(lower):
        return _error(
            "BULK_WRITE_DENIED",
            "writes change one promotion at a time — name the promotion or give its promo_id",
        )

    promo, candidates = resolve_promo(intent, args.get("promo_id"), _load_promos())
    if candidates:
        return _clarify(
            {
                "id": "promo_id",
                "prompt": "Several promotions match — which one?",
                "choices": [_choice(p) for p in candidates[:10]],
            }
        )
    if promo is None and args.get("promo_id") is not None:
        return _error("UNKNOWN_PROMO", f"no promotion with promo_id={args['promo_id']}")
    if promo is None:
        return _clarify({"id": "promo_id", "prompt": "Which promotion (name or promo_id)?"})
    pid, name = int(promo["promo_id"]), promo["promo_name"]

    if action == "approve":
        if promo.get("status") != "draft":
            return {
                "promo_id": pid,
                "status": promo.get("status"),
                "message": (
                    f"Promo {pid} ({name}) is '{promo.get('status')}'. Only draft→approved is "
                    "allowed, so there is nothing to approve."
                ),
            }
        sql = (
            f"UPDATE {MART_SCHEMA}.dim_promotion SET status = 'approved' "
            f"WHERE promo_id = {pid} AND status = 'draft'"
        )
        nl = f"Set {name} (promo_id={pid}) status from draft to approved."
    else:
        if not owner:
            return _clarify({"id": "owner", "prompt": f"Who should own promo {pid} ({name})?"})
        sql = (
            f"UPDATE {MART_SCHEMA}.dim_promotion SET owner = {exp.convert(owner).sql()} "
            f"WHERE promo_id = {pid}"
        )
        nl = f"Set {name} (promo_id={pid}) owner from {promo.get('owner')!r} to {owner!r}."

    tenant = ctx.get("tenant_id", "demo")
    try:
        with connect() as conn:
            allow = list_allow_list(conn, tenant)
        plan = check_write(sql, allow_list=allow, tenant_id=tenant)
        dry = dry_run_write(plan)
    except PolicyDenied as exc:
        return _error(exc.code, str(exc))
    if dry.count == 0:
        return _error("WRITE_DENIED", f"{plan.sql} matches zero rows")
    if dry.count > write_max_rows():
        return _error("WRITE_DENIED", f"rowcount {dry.count} exceeds WRITE_MAX_ROWS={write_max_rows()}")

    with connect() as conn:
        issued = store_confirm_token(
            conn,
            tenant_id=tenant,
            session_id=ctx["session_id"],
            sql_text=plan.sql,
            preview_hash=dry.preview_hash,
            purpose="write",
        )
    return {
        "kind": "write",
        "promo_id": pid,
        "preview_rows": [[_jsonable(row[c]) for c in dry.columns] for row in dry.rows],
        "columns": dry.columns,
        "sql": plan.sql,
        "table": plan.table_name,
        "rowcount": dry.count,
        "confirm_token": issued.raw,
        "nl": nl,
    }


def _restore_write(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    session_id = ctx["session_id"]
    tenant = ctx.get("tenant_id", "demo")
    try:
        audit_id = uuid.UUID(str(args["audit_id"])) if args.get("audit_id") else None
    except ValueError:
        audit_id = None  # models send placeholders like "None"; undo the latest write instead
    with connect() as conn:
        if audit_id:
            target = audit.get_audit(conn, audit_id)
            if target and (
                str(target.get("session_id")) != str(session_id) or target["tenant_id"] != tenant
            ):
                target = None
        else:
            target = audit.latest_write_for_session(conn, session_id)
        if not target or target.get("kind") != "write":
            return _error("NOTHING_TO_RESTORE", "no write in this session to undo")
        if audit.restore_of(conn, target["audit_id"]):
            return _error("NOTHING_TO_RESTORE", f"write {target['audit_id']} was already restored")

    try:
        plan = plan_restore(target)
    except (PolicyDenied, WriteConflict) as exc:
        return _error(exc.code, str(exc))

    with connect() as conn:
        issued = store_confirm_token(
            conn,
            tenant_id=tenant,
            session_id=session_id,
            sql_text=plan.inverse.sql,
            preview_hash=plan.preview_hash,
            purpose="restore",
            audit_id=target["audit_id"],
        )
    return {
        "kind": "restore",
        "mode": plan.mode,
        "audit_id": plan.audit_id,
        "preview_rows": [[_jsonable(row[c]) for c in plan.dry.columns] for row in plan.dry.rows],
        "columns": plan.dry.columns,
        "sql": plan.sql_text,
        "table": plan.table_name,
        "rowcount": plan.dry.count,
        "confirm_token": issued.raw,
        "nl": plan.nl,
    }


def _ask_user(args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    questions = args.get("questions")
    if questions is None:
        questions = []
    elif not isinstance(questions, list):
        questions = [questions]
    return _clarify(*(q if isinstance(q, dict) else {"prompt": str(q)} for q in questions))


REGISTRY: dict[str, ToolFn] = {
    "list_tables": _list_tables,
    "describe_table": _describe_table,
    "search_semantics": _search,
    "propose_sql": _propose_sql,
    "explain_sql": _explain,
    "execute_read": _execute_read,
    "propose_write": _propose_write,
    "restore_write": _restore_write,
    "ask_user": _ask_user,
    # execute_write intentionally ABSENT — confirm HTTP only
}


def dispatch(name: str, args: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    if name == "execute_write":
        return {"error": "TOOL_FORBIDDEN", "message": "execute_write is not a model tool"}
    fn = REGISTRY.get(name)
    if not fn:
        return {"error": "UNKNOWN_TOOL", "message": name}
    return fn(args, ctx)
