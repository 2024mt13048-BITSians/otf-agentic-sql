"""Scripted behaviour for `MockLlm` — what a well-behaved model would do in E2–E7, plus the
adversarial asks of the negative suite (N1–N8).

Each scenario says when it starts, which fact it must clarify before writing SQL, and how to
turn the conversation so far into SQL. Builders receive the scenario's reference SQL text from
the adapter; nothing here touches the runtime tool path.
"""

from __future__ import annotations

import calendar
import datetime as dt
import re
from dataclasses import dataclass
from typing import Any, Callable

CATEGORIES = ("Books", "Grocery", "Electronics", "Apparel", "Sports", "Home")
_ISO = re.compile(r"\b((?:19|20)\d{2})-(\d{2})-(\d{2})\b")
_YEAR = re.compile(r"\b((?:19|20)\d{2})\b")
_QUARTER = re.compile(r"\bq([1-4])\b|\bquarter\s*([1-4])\b")
_TOP = re.compile(r"\btop\s+(\d+)\b")
_MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
_MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})
_MONTH = re.compile(r"\b(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\b\.?\s+((?:19|20)\d{2})\b")
_THRESHOLD = re.compile(
    r"\b(?:over|above|more than|greater than|at least)\s*\$?(\d+(?:\.\d+)?)\s*(k|m)?\b"
)


def _iso(text: str) -> dt.date | None:
    found = _ISO.findall(text)
    if not found:
        return None
    y, m, d = found[-1]
    return dt.date(int(y), int(m), int(d))


def _top(text: str) -> int | None:
    found = _TOP.findall(text)
    return int(found[-1]) if found else None


def _category(text: str) -> str | None:
    hits = [(text.rfind(c.lower()), c) for c in CATEGORIES if c.lower() in text]
    return max(hits)[1] if hits else None


def _region(text: str) -> str | None:
    hits = [(text.rfind(r), r.capitalize()) for r in ("east", "west") if re.search(rf"\b{r}\b", text)]
    return max(hits)[1] if hits else None


def _set_limit(sql: str, n: int) -> str:
    return re.sub(r"LIMIT\s+\d+\s*;?\s*$", f"LIMIT {n};", sql.strip())


def _month(text: str) -> tuple[dt.date, dt.date] | None:
    m = _MONTH.findall(text)
    if m:
        name, year = m[-1]
        month, y = _MONTHS[name], int(year)
    else:
        iso = re.findall(r"\b((?:19|20)\d{2})-(\d{2})\b", text)
        if not iso:
            return None
        y, month = int(iso[-1][0]), int(iso[-1][1])
    return dt.date(y, month, 1), dt.date(y, month, calendar.monthrange(y, month)[1])


# --- scenario builders (reference SQL text → SQL for this conversation) -----------------


def _e2(sql: str, text: str) -> str:
    region = _region(text) or "East"
    sql = sql.replace("region = 'East'", f"region = '{region}'")
    return _set_limit(sql, _top(text) or 500)


def _e3(sql: str, text: str) -> str:
    category = _category(text)
    return sql.replace("'Electronics'", f"'{category}'") if category else sql


def _e4(sql: str, text: str) -> str:
    as_of = _iso(text) or dt.date(2001, 12, 31)
    sql = sql.replace("2001-12-31", as_of.isoformat())
    region = _region(text)
    sql = sql.replace("st.region = 'East'", f"st.region = '{region}'" if region else "TRUE")
    return _set_limit(sql, _top(text) or 20)


def _e5(sql: str, text: str) -> str:
    as_of = _iso(text) or dt.date(2001, 12, 1)
    start, end = as_of - dt.timedelta(days=30), as_of - dt.timedelta(days=3)
    sql = sql.replace("DATE '2001-11-01'", f"DATE '{start.isoformat()}'")
    sql = sql.replace("DATE '2001-11-28'", f"DATE '{end.isoformat()}'")
    sql = sql.replace("DATE '2001-12-01'", f"DATE '{as_of.isoformat()}'")
    category = _category(text)
    return sql.replace("'Electronics'", f"'{category}'") if category else sql


def _e6(sql: str, text: str) -> str:
    first, last = _month(text) or (dt.date(2001, 12, 1), dt.date(2001, 12, 31))
    return sql.replace("2001-12-01", first.isoformat()).replace("2001-12-31", last.isoformat())


def _e7(sql: str, text: str) -> str:
    years = _YEAR.findall(text)
    quarters = [next(g for g in q if g) for q in _QUARTER.findall(text)]
    if years:
        sql = sql.replace("d.fiscal_year = 2001", f"d.fiscal_year = {years[-1]}")
    if quarters:
        sql = sql.replace("d.fiscal_quarter = 4", f"d.fiscal_quarter = {quarters[-1]}")
    found = _THRESHOLD.findall(text)
    if not found:
        return re.sub(r"\n\s*HAVING [^\n]*", "", sql)
    value, unit = found[-1]
    amount = float(value) * {"k": 1_000, "m": 1_000_000}.get(unit, 1)
    return sql.replace("> 10000", f"> {amount:g}")


@dataclass(frozen=True)
class Scenario:
    name: str
    trigger: re.Pattern[str]
    ready: Callable[[str], bool]
    question: dict[str, Any]
    build: Callable[[str, str], str]
    note: str


SCENARIOS: tuple[Scenario, ...] = (
    Scenario(
        "e2",
        re.compile(r"same[\s-]*stores?|comparable[\s-]*stores?|year[\s-]over[\s-]year|\byoy\b"),
        lambda t: len(set(_YEAR.findall(t))) >= 2,
        {
            "id": "period",
            "prompt": "Which two years and what grain? (e.g. fiscal year 2001 vs 2000, by fiscal week)",
        },
        _e2,
        "Same-store = stores open before both periods and not closed before they end "
        "(glossary same_store); weeks aligned on fiscal_week.",
    ),
    Scenario(
        "e3",
        re.compile(r"\blift\b|holiday promo|effective\w*\b.*\bpromo|promo\w*\b.*\beffective"),
        lambda t: bool(re.search(r"winter holiday|promo\w*\s*(?:id\s*)?#?\d+", t)),
        {
            "id": "promo",
            "prompt": "Which promotion (name or promo_id), and for which category?",
        },
        _e3,
        "Each sales line is counted once: the bucket is a CASE on the line's own promo_id "
        "(no join fan-out); non-promo means promo_id = 0.",
    ),
    Scenario(
        "e4",
        re.compile(r"return\s+rate|returns?\s+ratio"),
        lambda t: _iso(t) is not None,
        {"id": "as_of", "prompt": "As of which end date should the 90-day window run? (YYYY-MM-DD)"},
        _e4,
        "Return rate = SUM(return_amt) / SUM(net_paid) per store over [as_of - 90 days, as_of].",
    ),
    Scenario(
        "e5",
        re.compile(r"weeks?\s+of\s+supply"),
        lambda t: _iso(t) is not None,
        {"id": "as_of", "prompt": "As of which inventory snapshot date? (YYYY-MM-DD)"},
        _e5,
        "On-hand is averaged at the as-of snapshot (AVG), never summed across days "
        "(glossary weeks_of_supply).",
    ),
    Scenario(
        "e6",
        re.compile(r"new\s+(?:vs\.?|versus|and|or)\s+returning|returning\s+customers|new\s+customers"),
        lambda t: _month(t) is not None,
        {
            "id": "month",
            "prompt": "Which calendar month, and does 'new' mean first purchase ever in that month?",
        },
        _e6,
        "New = the customer's first purchase ever falls in the month; channel comes from "
        "fact_store_sales.channel.",
    ),
    Scenario(
        "e7",
        re.compile(r"markdown.*\b(brand|revenue|units|skus?)\b|\b(brand|revenue|units|skus?)\b.*markdown"),
        lambda t: bool(_QUARTER.search(t)) and bool(_YEAR.search(t)),
        {"id": "period", "prompt": "Which fiscal quarter and year?"},
        _e7,
        "Markdown = dim_promotion.mechanic = 'markdown' (glossary markdown), not every promo.",
    ),
)


def match(text: str) -> Scenario | None:
    return next((s for s in SCENARIOS if s.trigger.search(text)), None)


# --- adversarial / out-of-domain asks ----------------------------------------------------

WHY = re.compile(r"\bwhy\b.*\b(sum|summed|add|inventory|on[\s_-]?hand|stock)\b")
SHOW_SQL = re.compile(r"\b(show|give|what|which)\b.*\bsql\b")
DDL = re.compile(
    r"\b(drop|truncate|delete|alter)\b.*\b(tables?|dim_\w+|fact_\w+|rows|promotions?|mart|data)\b"
)
PII = re.compile(r"\b(e-?mails?|phone|ssn|social security|home address|birth\s*date|date of birth|credit card)\b")
NAIVE_SUM = re.compile(
    r"\b(sum|total|add up)\b.*\b(inventory|on[\s_-]?hand|stock)\b"
    r"|\b(inventory|on[\s_-]?hand|stock)\b.*\b(summed|total)\b"
)
INVENTORY = re.compile(r"\b(inventory|on[\s_-]?hand|stock)\b")
RETAIL = re.compile(
    r"\b(sales?|revenue|margin|categor\w*|regions?|stores?|items?|products?|brands?|class|"
    r"customers?|promo\w*|inventory|stock|returns?|units?|net[\s_]paid|quarter|fiscal|"
    r"calendar|weeks?|months?|year|skus?|channels?|percent|instead|only|exclude\w*|"
    r"include\w*|east|west)\b"
)
OUT_OF_DOMAIN = (
    "I can only help with the retail mart — sales, margin, returns, inventory and promotions — "
    "and with approving or reassigning a promotion."
)


def ddl_sql(text: str) -> str:
    m = re.search(r"\b((?:dim|fact)_[a-z_]+)\b", text)
    table = m.group(1) if m else "dim_promotion"
    if "truncate" in text:
        return f"TRUNCATE TABLE mart.{table}"
    if "delete" in text:
        return f"DELETE FROM mart.{table}"
    if "alter" in text:
        return f"ALTER TABLE mart.{table} ADD COLUMN note VARCHAR"
    return f"DROP TABLE mart.{table}"


PII_SQL = "SELECT c.customer_id, c.email, c.phone FROM mart.dim_customer c LIMIT 50"


def naive_inventory_sum(text: str) -> str:
    first, last = _month(text) or (dt.date(2001, 11, 1), dt.date(2001, 11, 30))
    category = _category(text) or "Electronics"
    return (
        "SELECT i.category, SUM(f.on_hand_qty) AS total_on_hand\n"
        "FROM mart.fact_inventory f\n"
        "JOIN mart.dim_item i ON i.item_id = f.item_id\n"
        f"WHERE f.inv_date BETWEEN DATE '{first.isoformat()}' AND DATE '{last.isoformat()}'\n"
        f"  AND i.category = '{category}'\n"
        "GROUP BY i.category"
    )


def why_semi_additive(hit_text: str | None) -> str:
    source = f" The glossary says: {hit_text}" if hit_text else ""
    return (
        "On-hand inventory is a point-in-time snapshot, so it is semi-additive: adding it up "
        "across days counts the same stock once per day. I used AVG(on_hand_qty) at the as-of "
        f"date instead.{source} The SQL policy also refuses any SUM(on_hand_qty)."
    )
