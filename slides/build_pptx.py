#!/usr/bin/env python3
"""Build the v1.0 outline deck as a .pptx using only the standard library.

python-pptx is unavailable on this machine (PEP 668 externally-managed env), so the
OOXML package is assembled directly. Content mirrors slides/index.html one-to-one;
change both together, per ADR 0002.

Usage: python3 slides/build_pptx.py [output.pptx]
"""

from __future__ import annotations

import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape

EMU_PER_INCH = 914400
SLIDE_W = int(13.333 * EMU_PER_INCH)
SLIDE_H = int(7.5 * EMU_PER_INCH)

BG = "0B1020"
CARD_BG = "141C33"
CARD_LINE = "26314F"
INK = "EEF2FF"
BODY = "D7E0F7"
MUTED = "9AA8C7"
ACCENT = "57D9C0"
ACCENT_2 = "FFB86B"
WARN = "FF7A90"


def inch(value: float) -> int:
    return int(value * EMU_PER_INCH)


@dataclass
class Card:
    heading: str
    bullets: list[str] = field(default_factory=list)
    body: str = ""
    accent: str = ACCENT_2


@dataclass
class Node:
    """One box in a flow or design diagram."""

    label: str
    detail: str = ""
    tone: str = "accent"


@dataclass
class FlowDiagram:
    """Left-to-right steps. title is the panel caption."""

    title: str
    nodes: list[Node]


@dataclass
class DesignDiagram:
    """Stacked rows of components. title is the panel caption."""

    title: str
    rows: list[list[Node]]


@dataclass
class Slide:
    eyebrow: str
    title: str
    footer: str
    lede: str = ""
    chips: str = ""
    left: list[Card] = field(default_factory=list)
    right: list[Card] = field(default_factory=list)
    left_width: float = 5.7
    flow: FlowDiagram | None = None
    design: DesignDiagram | None = None


DECK: list[Slide] = [
    Slide(
        eyebrow="DESIGN BASELINE · v1.0 FROZEN · 2026-08-19",
        title="Agentic AI on Open Table Format metadata",
        footer="Agentic AI on OTF metadata",
        lede=(
            "Use Iceberg / Delta / Hudi metadata as a permission-aware semantic grounding layer, "
            "then let an agent clarify intent, generate SQL, execute a read or a controlled write, "
            "and explain the result — adapting to the domain of the tables in the session."
        ),
        chips="Personal lake first  ·  SaaS-shaped seams  ·  Enterprise analytics scenarios  ·  Confirm-gated writes",
    ),
    Slide(
        eyebrow="PROBLEM & LOCKED DECISIONS",
        title="People want outcomes, not schemas",
        footer="Problem & locked decisions",
        left=[
            Card(
                "What they actually ask",
                [
                    "Lookup and filter — subscriptions expiring in two to three weeks",
                    "Cross-table planning — can I take leave for this hike given my calendar?",
                    "Safe updates — drop the priority on that sync",
                    "Warehouse-grade analytics — which categories are hurting margin this fiscal quarter? Is the sales mart safe to report on?",
                ],
            ),
            Card(
                "The gap",
                body=(
                    "OTF already solves reading the right files. The agent has to solve asking the right "
                    "question, writing the right SQL, and mutating only on clear intent."
                ),
                accent=ACCENT,
            ),
        ],
        right=[
            Card(
                "Locked for v1",
                [
                    "Tenancy — personal lake first, tenant_id seams designed in",
                    "Mutability — read-heavy; writes need preview, confirm, allow-list",
                    "Latency — not an SLO; DuckDB or Spark SQL is fine",
                    "Glossary — data owner curates metrics; agent never invents them",
                    "Format — Iceberg only in v1",
                ],
            )
        ],
    ),
    Slide(
        eyebrow="MENTAL MODEL",
        title="OTF is a metadata protocol, not a database",
        footer="How OTF fits",
        left_width=5.1,
        left=[
            Card(
                "Metadata trees",
                [
                    "Iceberg — catalog, metadata JSON, manifest list, manifests with min/max stats, data files",
                    "Delta — _delta_log plus checkpoints",
                    "Hudi — timeline plus metadata table; strong for upserts and CDC",
                ],
            ),
            Card(
                "Where the agent sits",
                body=(
                    "Above catalog and table metadata, calling the query engine. It never invents file "
                    "paths or scans raw Parquet itself."
                ),
                accent=ACCENT,
            ),
        ],
        right=[
            Card(
                "Who owns which layer",
                [
                    "Catalog — namespaces, table pointers, access hooks (Glue, Nessie, Polaris, Unity)",
                    "Table metadata — schema, partitions, snapshots, stats, manifests (Iceberg, Delta, Hudi)",
                    "Data files — Parquet, ORC, Avro on object storage",
                    "Query engine — parses SQL, prunes with metadata, executes (Trino, Spark, DuckDB, Flink)",
                    "Pruning is why big questions stay cheap: statistics eliminate files before a byte is read",
                ],
            )
        ],
    ),
    Slide(
        eyebrow="ARCHITECTURE",
        title="Four planes, one hard boundary",
        footer="Four planes",
        left=[
            Card(
                "The planes",
                [
                    "Conversation — chat UI, session state, persona and skill selection",
                    "Agent — intent router (lookup, planner, updater), clarifying questions, SQL generation and validation, tools",
                    "Semantic / RAG — session table set, schema and comments, owner glossary, safe samples, join hints",
                    "Execution — query engine, Iceberg catalog, write allow-list and confirm, read and mutation audit",
                ],
            )
        ],
        right=[
            Card(
                "The boundary that keeps it honest",
                body=(
                    "RAG carries semantics and discovery: names, comments, glossary, join candidates, capped "
                    "enums. The engine and OTF carry truth, pruning, and commits. Row data never enters the index."
                ),
                accent=ACCENT,
            ),
            Card(
                "Write protocol",
                [
                    "Propose a diff in words plus UPDATE or MERGE",
                    "Show the affected rows with a SELECT first",
                    "User confirms explicitly",
                    "Enforce owner allow-list and a keyed predicate — never an unbounded update",
                    "Audit SQL, row count, and before/after Iceberg snapshot ids",
                ],
            ),
        ],
    ),
    Slide(
        eyebrow="SCENARIO S3 · ENTERPRISE · RETAIL",
        title="Merchandising: margin & markdown effectiveness",
        footer="Scenario S3 — retail merchandising",
        chips=(
            "fact_sales_line (order-line grain)  ·  dim_product_scd2  ·  dim_store  ·  "
            "dim_date (fiscal)  ·  fact_inventory_snapshot (semi-additive)  ·  dim_promotion"
        ),
        left_width=6.4,
        left=[
            Card(
                "The conversation",
                [
                    "Which categories are hurting margin this quarter? — clarify fiscal vs calendar, banner scope, returns in or out",
                    "Fiscal Q3, EU banners, no returns — join fiscal period and region, keep the order_ts partition predicate",
                    "Split by promo mechanic, show weeks of supply — average the snapshot measure, never sum it",
                    "Same-store versus last year — stores open in both periods, aligned on fiscal week",
                    "Approve the Winter Clearance markdown — preview, confirm, keyed UPDATE draft to approved",
                ],
            )
        ],
        right=[
            Card(
                "What it tests",
                [
                    "Point-in-time SCD2 joins on effective_from and effective_to, not is_current",
                    "Semi-additive inventory and fan-out across mismatched grains",
                    "Fiscal calendar discipline before any period comparison",
                    "Owner glossary for margin and comparable-store definitions",
                ],
            ),
            Card(
                "Failure modes it catches",
                body=(
                    "Summing on-hand quantity across days, restating history with today's product attributes, "
                    "and full scans with no time predicate."
                ),
                accent=WARN,
            ),
        ],
    ),
    Slide(
        eyebrow="SCENARIO S7 · ENTERPRISE · DATA ENGINEERING",
        title="Warehouse ops: can I trust this table right now?",
        footer="Scenario S7 — warehouse operations",
        chips="pipeline_run  ·  table_freshness_sla  ·  dq_check_result  ·  dq_exception  ·  table_lineage_edge",
        left_width=6.4,
        left=[
            Card(
                "The conversation",
                [
                    "Is the sales mart safe to report on? — latest committed run against max_lag_minutes, plus failing blocking checks",
                    "It is 40 minutes late, what is upstream? — walk lineage up, name the failed parent, not the symptom",
                    "Which P0 tables missed SLA this week, and what did reruns cost? — breaches by criticality, summed cost",
                    "Waive that warning until Friday — preview, confirm, keyed update with an expiry; refuse blocking checks unless owner",
                    "Kick off a backfill — the agent flags the request, the orchestrator runs it",
                ],
            )
        ],
        right=[
            Card(
                "Why it earns its place",
                [
                    "It is the question every analyst asks before any other",
                    "The write is small, auditable, and always expires",
                    "Lineage turns a symptom into a root cause",
                    "The Iceberg snapshot id makes the answer reproducible tomorrow",
                ],
            ),
            Card(
                "Hard limits",
                body=(
                    "No waiving a blocking check without owner identity, no status update without an "
                    "exception_id, and a run that succeeded with zero rows is a suspect, not a pass."
                ),
                accent=WARN,
            ),
        ],
    ),
    Slide(
        eyebrow="PATH FORWARD",
        title="MVP, evidence, and what is still open",
        footer="Path forward",
        left=[
            Card(
                "MVP path",
                [
                    "Iceberg plus DuckDB or Spark, with a Postgres control plane",
                    "Hybrid RAG: cold catalog index, warm session pack",
                    "S1 to S7 as the eval suite — four personal, three enterprise",
                    "Solid read path first, then confirm-gated writes on two or three allow-listed columns",
                ],
            ),
            Card(
                "How we know it works",
                [
                    "SQL validity and correct time windows",
                    "One high-leverage clarification, not five weak ones",
                    "Write confirm accept rate, and zero unbounded updates",
                    "Scenarios run under tenant_id = personal with no code forks",
                ],
            ),
        ],
        right=[
            Card(
                "Open for v1.1",
                [
                    "How long Iceberg-only before Delta or Hudi",
                    "Which columns are write-allow-listed in the demo dataset",
                    "Soft-delete versus hard update for state changes",
                    "MinIO locally versus a cloud bucket",
                    "Whether banking (S5) stays strictly read-only",
                ],
            ),
            Card(
                "v1.0 is frozen",
                body=(
                    "Corrections only. Scope changes go to the v1.1 backlog in CHANGELOG.md. "
                    "Implementation starts against this baseline."
                ),
                accent=ACCENT,
            ),
        ],
    ),
]


def run(text: str, size: int, color: str, bold: bool = False, italic: bool = False) -> str:
    return (
        f'<a:r><a:rPr lang="en-US" sz="{size}" b="{int(bold)}" i="{int(italic)}" dirty="0">'
        f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
        f'<a:latin typeface="Segoe UI"/></a:rPr>'
        f"<a:t>{escape(text)}</a:t></a:r>"
    )


def para(
    text: str,
    size: int,
    color: str,
    bold: bool = False,
    bullet: bool = False,
    space_before: int = 0,
    line_spacing: int = 100,
) -> str:
    indent = ' marL="200025" indent="-200025"' if bullet else ' marL="0" indent="0"'
    bullet_xml = (
        f'<a:buClr><a:srgbClr val="{ACCENT}"/></a:buClr><a:buChar char="\u2022"/>'
        if bullet
        else "<a:buNone/>"
    )
    return (
        f'<a:p><a:pPr{indent} algn="l">'
        f'<a:lnSpc><a:spcPct val="{line_spacing * 1000}"/></a:lnSpc>'
        f'<a:spcBef><a:spcPts val="{space_before}"/></a:spcBef>'
        f"{bullet_xml}</a:pPr>{run(text, size, color, bold)}</a:p>"
    )


def textbox(shape_id: int, name: str, x: int, y: int, cx: int, cy: int, paragraphs: str) -> str:
    return (
        f"<p:sp><p:nvSpPr>"
        f'<p:cNvPr id="{shape_id}" name="{escape(name)}"/>'
        f'<p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
        f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
        f'<p:txBody><a:bodyPr wrap="square" lIns="0" tIns="0" rIns="0" bIns="0" anchor="t">'
        f"<a:normAutofit/></a:bodyPr><a:lstStyle/>{paragraphs}</p:txBody></p:sp>"
    )


TONE = {"accent": ACCENT, "accent2": ACCENT_2, "warn": WARN, "muted": MUTED}


def filled_box(
    shape_id: int,
    name: str,
    x: int,
    y: int,
    cx: int,
    cy: int,
    fill: str,
    line: str,
    paragraphs: str,
    preset: str = "roundRect",
    anchor: str = "ctr",
) -> str:
    geom = f'<a:prstGeom prst="{preset}"><a:avLst/></a:prstGeom>'
    if preset == "roundRect":
        geom = (
            '<a:prstGeom prst="roundRect"><a:avLst>'
            '<a:gd name="adj" fmla="val 12000"/></a:avLst></a:prstGeom>'
        )
    return (
        f"<p:sp><p:nvSpPr>"
        f'<p:cNvPr id="{shape_id}" name="{escape(name)}"/>'
        f"<p:cNvSpPr/><p:nvPr/></p:nvSpPr>"
        f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        f"{geom}"
        f'<a:solidFill><a:srgbClr val="{fill}"/></a:solidFill>'
        f'<a:ln w="9525"><a:solidFill><a:srgbClr val="{line}"/></a:solidFill></a:ln>'
        f"</p:spPr><p:txBody>"
        f'<a:bodyPr wrap="square" lIns="36000" tIns="20000" rIns="36000" bIns="20000" anchor="{anchor}">'
        f"</a:bodyPr><a:lstStyle/>{paragraphs}</p:txBody></p:sp>"
    )


def _node_paragraphs(node: Node) -> str:
    color = TONE.get(node.tone, ACCENT)
    parts = para(node.label, 900, color, bold=True, line_spacing=100)
    if node.detail:
        parts += para(node.detail, 750, MUTED, line_spacing=100)
    return parts


def _flow_panel(diagram: FlowDiagram, shape_id: int, x: float, y: float, w: float, h: float) -> tuple[str, int]:
    xml = [
        filled_box(
            shape_id, "Flow panel", inch(x), inch(y), inch(w), inch(h),
            CARD_BG, CARD_LINE, para(diagram.title, 1000, ACCENT, bold=True),
            anchor="t",
        )
    ]
    shape_id += 1
    nodes = diagram.nodes
    if not nodes:
        return "".join(xml), shape_id
    pad = 0.12
    arrow_w = 0.18
    n = len(nodes)
    inner_w = w - pad * 2
    box_w = (inner_w - (n - 1) * arrow_w) / n
    box_h = h - 0.50
    box_y = y + 0.38
    cursor = x + pad
    for i, node in enumerate(nodes):
        xml.append(
            filled_box(
                shape_id, f"Flow {node.label}",
                inch(cursor), inch(box_y), inch(box_w - 0.04), inch(box_h),
                "10182E", TONE.get(node.tone, ACCENT), _node_paragraphs(node),
            )
        )
        shape_id += 1
        cursor += box_w
        if i < n - 1:
            xml.append(
                filled_box(
                    shape_id, "Arrow",
                    inch(cursor - 0.02), inch(box_y + box_h / 2 - 0.08),
                    inch(arrow_w), inch(0.16),
                    ACCENT, ACCENT, para("", 800, ACCENT), preset="rightArrow",
                )
            )
            shape_id += 1
            cursor += arrow_w - 0.04
    return "".join(xml), shape_id


def _design_panel(diagram: DesignDiagram, shape_id: int, x: float, y: float, w: float, h: float) -> tuple[str, int]:
    xml = [
        filled_box(
            shape_id, "Design panel", inch(x), inch(y), inch(w), inch(h),
            CARD_BG, CARD_LINE, para(diagram.title, 1000, ACCENT_2, bold=True),
            anchor="t",
        )
    ]
    shape_id += 1
    rows = diagram.rows
    if not rows:
        return "".join(xml), shape_id
    pad = 0.12
    gap = 0.08
    top = y + 0.36
    avail = h - 0.48
    row_h = (avail - gap * (len(rows) - 1)) / len(rows)
    for row in rows:
        if not row:
            continue
        box_w = (w - pad * 2 - gap * (len(row) - 1)) / len(row)
        cx = x + pad
        for node in row:
            xml.append(
                filled_box(
                    shape_id, f"Design {node.label}",
                    inch(cx), inch(top), inch(box_w), inch(row_h),
                    "10182E", TONE.get(node.tone, ACCENT_2), _node_paragraphs(node),
                )
            )
            shape_id += 1
            cx += box_w + gap
        top += row_h + gap
    return "".join(xml), shape_id


def render_diagram_band(
    slide: Slide, shape_id: int, y: float, height: float
) -> tuple[str, int]:
    """Draw the flow panel and the design panel side by side."""
    x = 0.45
    total_w = 12.43
    gap = 0.16
    panel_w = (total_w - gap) / 2
    xml = []
    if slide.flow:
        part, shape_id = _flow_panel(slide.flow, shape_id, x, y, panel_w, height)
        xml.append(part)
    if slide.design:
        part, shape_id = _design_panel(
            slide.design, shape_id, x + panel_w + gap, y, panel_w, height
        )
        xml.append(part)
    return "".join(xml), shape_id


def card_shape(shape_id: int, x: int, y: int, cx: int, cy: int, accent: str) -> str:
    return (
        f"<p:sp><p:nvSpPr>"
        f'<p:cNvPr id="{shape_id}" name="Card {shape_id}"/>'
        f"<p:cNvSpPr/><p:nvPr/></p:nvSpPr>"
        f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        f'<a:prstGeom prst="roundRect"><a:avLst><a:gd name="adj" fmla="val 5000"/></a:avLst></a:prstGeom>'
        f'<a:solidFill><a:srgbClr val="{CARD_BG}"/></a:solidFill>'
        f'<a:ln w="12700"><a:solidFill><a:srgbClr val="{CARD_LINE}"/></a:solidFill></a:ln>'
        f"</p:spPr><p:txBody><a:bodyPr/><a:lstStyle/><a:p/></p:txBody></p:sp>"
    )


def accent_bar(shape_id: int, x: int, y: int, cy: int, color: str) -> str:
    return (
        f"<p:sp><p:nvSpPr>"
        f'<p:cNvPr id="{shape_id}" name="Accent {shape_id}"/>'
        f"<p:cNvSpPr/><p:nvPr/></p:nvSpPr>"
        f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{inch(0.045)}" cy="{cy}"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
        f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill><a:ln><a:noFill/></a:ln>'
        f"</p:spPr><p:txBody><a:bodyPr/><a:lstStyle/><a:p/></p:txBody></p:sp>"
    )


CARD_GAP = 0.22
PARA_GAP = 0.07  # 5pt spcBef, in inches
BODY_BOTTOM = 6.8


def estimate_height(card: Card, width_in: float, body_sz: int, head_sz: int) -> float:
    """Estimate rendered card height in inches.

    Text width per line assumes an average glyph advance of ~0.52em for Segoe UI,
    which is close enough to keep cards off the footer without a real text engine.
    """
    body_pt = body_sz / 100
    chars_per_line = max(16, int(width_in * 72 / (0.52 * body_pt)))
    line_in = body_pt * 1.3 / 72

    bullet_chars = max(16, int((width_in - 0.22) * 72 / (0.52 * body_pt)))  # bullet hanging indent

    height = 0.26 + (head_sz / 100) * 1.35 / 72  # top padding + heading
    for text in card.bullets:
        height += PARA_GAP + max(1, -(-len(text) // bullet_chars)) * line_in
    if card.body:
        height += PARA_GAP + max(1, -(-len(card.body) // chars_per_line)) * line_in
    return (height + 0.26) * 1.06  # slack: no real text engine to measure against


def fit_column(cards: list[Card], width: float, available: float) -> tuple[int, int]:
    """Pick the largest readable body size whose column still fits above the footer."""
    for body_sz in (1150, 1080, 1020, 960, 900, 850):
        head_sz = max(1250, body_sz + 300)
        total = sum(estimate_height(c, width - 0.55, body_sz, head_sz) for c in cards)
        total += CARD_GAP * max(0, len(cards) - 1)
        if total <= available:
            return body_sz, head_sz
    return 850, 1250


def render_column(cards: list[Card], shape_id: int, x: float, y: float, width: float) -> tuple[str, int]:
    if not cards:
        return "", shape_id

    body_sz, head_sz = fit_column(cards, width, BODY_BOTTOM - y)
    xml = []
    cursor = y
    for card in cards:
        height = estimate_height(card, width - 0.55, body_sz, head_sz)
        xml.append(card_shape(shape_id, inch(x), inch(cursor), inch(width), inch(height), card.accent))
        shape_id += 1
        xml.append(accent_bar(shape_id, inch(x), inch(cursor + 0.18), inch(height - 0.36), card.accent))
        shape_id += 1

        paragraphs = [para(card.heading, head_sz, card.accent, bold=True)]
        for bullet in card.bullets:
            paragraphs.append(para(bullet, body_sz, BODY, bullet=True, space_before=500, line_spacing=105))
        if card.body:
            paragraphs.append(para(card.body, body_sz, BODY, space_before=500, line_spacing=110))

        xml.append(
            textbox(
                shape_id,
                f"Card text {shape_id}",
                inch(x + 0.3),
                inch(cursor + 0.26),
                inch(width - 0.55),
                inch(height - 0.45),
                "".join(paragraphs),
            )
        )
        shape_id += 1
        cursor += height + CARD_GAP
    return "".join(xml), shape_id


def _footer(shape_id: int, slide: Slide, number: int, total: int) -> tuple[str, int]:
    footer = textbox(
        shape_id,
        "Footer",
        inch(0.45),
        inch(7.05),
        inch(9.2),
        inch(0.28),
        para(slide.footer, 1000, MUTED),
    )
    shape_id += 1
    number_box = textbox(
        shape_id,
        "Slide number",
        inch(11.0),
        inch(7.05),
        inch(1.85),
        inch(0.28),
        f'<a:p><a:pPr algn="r"><a:buNone/></a:pPr>{run(f"{number} / {total}", 1000, MUTED)}</a:p>',
    )
    return footer + number_box, shape_id + 1


def _slide_xml(shapes: list[str]) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
        "<p:cSld><p:bg><p:bgPr>"
        f'<a:solidFill><a:srgbClr val="{BG}"/></a:solidFill><a:effectLst/>'
        "</p:bgPr></p:bg><p:spTree>"
        '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
        '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
        + "".join(shapes)
        + "</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>"
    )


def _render_slide_with_diagrams(slide: Slide, number: int, total: int) -> str:
    """Compact header, flow + design band, then the existing cards."""
    shapes: list[str] = []
    shape_id = 2
    shapes.append(
        textbox(
            shape_id, "Eyebrow", inch(0.45), inch(0.18), inch(12.2), inch(0.24),
            para(slide.eyebrow, 1000, ACCENT, bold=True),
        )
    )
    shape_id += 1
    shapes.append(
        textbox(
            shape_id, "Title", inch(0.45), inch(0.40), inch(12.4), inch(0.58),
            para(slide.title, 2000, INK, bold=True, line_spacing=100),
        )
    )
    shape_id += 1
    cursor = 1.02
    if slide.lede:
        shapes.append(
            textbox(
                shape_id, "Lede", inch(0.45), inch(cursor), inch(12.4), inch(0.86),
                para(slide.lede, 1200, BODY, line_spacing=108),
            )
        )
        shape_id += 1
        cursor += 0.90
    if slide.chips:
        shapes.append(
            textbox(
                shape_id, "Chips", inch(0.45), inch(cursor), inch(12.4), inch(0.26),
                para(slide.chips, 1100, ACCENT_2, bold=True),
            )
        )
        shape_id += 1
        cursor += 0.28
    diagram_h = 1.42 if slide.lede else 1.70
    band, shape_id = render_diagram_band(slide, shape_id, cursor, diagram_h)
    shapes.append(band)
    body_top = cursor + diagram_h + 0.08
    left_xml, shape_id = render_column(slide.left, shape_id, 0.45, body_top, slide.left_width)
    shapes.append(left_xml)
    right_x = 0.45 + slide.left_width + 0.28
    right_width = 12.88 - right_x
    right_xml, shape_id = render_column(slide.right, shape_id, right_x, body_top, right_width)
    shapes.append(right_xml)
    footer, _shape_id = _footer(shape_id, slide, number, total)
    shapes.append(footer)
    return _slide_xml(shapes)


def render_slide(slide: Slide, number: int, total: int) -> str:
    if slide.flow or slide.design:
        return _render_slide_with_diagrams(slide, number, total)
    shapes = []
    shape_id = 2
    is_title = number == 1

    shapes.append(
        textbox(
            shape_id,
            "Eyebrow",
            inch(0.7),
            inch(0.45),
            inch(12.0),
            inch(0.32),
            para(slide.eyebrow, 1100, ACCENT, bold=True),
        )
    )
    shape_id += 1

    shapes.append(
        textbox(
            shape_id,
            "Title",
            inch(0.7),
            inch(0.85),
            inch(11.6),
            inch(1.6 if is_title else 1.0),
            para(slide.title, 3600 if is_title else 2600, INK, bold=True, line_spacing=105),
        )
    )
    shape_id += 1

    body_top = 2.05
    if is_title:
        shapes.append(
            textbox(
                shape_id,
                "Lede",
                inch(0.7),
                inch(2.6),
                inch(10.8),
                inch(2.2),
                para(slide.lede, 1700, BODY, line_spacing=125),
            )
        )
        shape_id += 1
        shapes.append(
            textbox(
                shape_id,
                "Chips",
                inch(0.7),
                inch(5.1),
                inch(11.6),
                inch(0.4),
                para(slide.chips, 1250, ACCENT_2, bold=True),
            )
        )
        shape_id += 1
    else:
        if slide.chips:
            shapes.append(
                textbox(
                    shape_id,
                    "Chips",
                    inch(0.7),
                    inch(1.95),
                    inch(11.9),
                    inch(0.6),
                    para(slide.chips, 1150, ACCENT_2, line_spacing=110),
                )
            )
            shape_id += 1
            body_top = 2.62

        left_xml, shape_id = render_column(slide.left, shape_id, 0.7, body_top, slide.left_width)
        shapes.append(left_xml)
        right_x = 0.7 + slide.left_width + 0.35
        right_width = 12.63 - right_x
        right_xml, shape_id = render_column(slide.right, shape_id, right_x, body_top, right_width)
        shapes.append(right_xml)

    shapes.append(
        textbox(
            shape_id,
            "Footer",
            inch(0.7),
            inch(6.95),
            inch(9.0),
            inch(0.3),
            para(slide.footer, 1000, MUTED),
        )
    )
    shape_id += 1
    shapes.append(
        textbox(
            shape_id,
            "Slide number",
            inch(11.0),
            inch(6.95),
            inch(1.63),
            inch(0.3),
            f'<a:p><a:pPr algn="r"><a:buNone/></a:pPr>{run(f"{number} / {total}", 1000, MUTED)}</a:p>',
        )
    )

    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
        "<p:cSld><p:bg><p:bgPr>"
        f'<a:solidFill><a:srgbClr val="{BG}"/></a:solidFill><a:effectLst/>'
        "</p:bgPr></p:bg><p:spTree>"
        '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
        '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
        + "".join(shapes)
        + "</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>"
    )


CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>
<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>
<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>
<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>
{slide_overrides}
<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>
</Types>"""

ROOT_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>
</Relationships>"""

CORE_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
 xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/"
 xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<dc:title>{title}</dc:title>
<dc:subject>{subject}</dc:subject>
<cp:revision>1</cp:revision>
<dcterms:created xsi:type="dcterms:W3CDTF">2026-08-19T00:00:00Z</dcterms:created>
<dcterms:modified xsi:type="dcterms:W3CDTF">2026-08-19T00:00:00Z</dcterms:modified>
</cp:coreProperties>"""

APP_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"
 xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">
<Application>otf-agentic-sql slide builder</Application>
<Slides>{count}</Slides>
</Properties>"""

THEME_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="OTF Agentic">
<a:themeElements>
<a:clrScheme name="OTF"><a:dk1><a:srgbClr val="0B1020"/></a:dk1><a:lt1><a:srgbClr val="EEF2FF"/></a:lt1>
<a:dk2><a:srgbClr val="131A30"/></a:dk2><a:lt2><a:srgbClr val="D7E0F7"/></a:lt2>
<a:accent1><a:srgbClr val="57D9C0"/></a:accent1><a:accent2><a:srgbClr val="FFB86B"/></a:accent2>
<a:accent3><a:srgbClr val="FF7A90"/></a:accent3><a:accent4><a:srgbClr val="9AA8C7"/></a:accent4>
<a:accent5><a:srgbClr val="26314F"/></a:accent5><a:accent6><a:srgbClr val="141C33"/></a:accent6>
<a:hlink><a:srgbClr val="57D9C0"/></a:hlink><a:folHlink><a:srgbClr val="9AA8C7"/></a:folHlink></a:clrScheme>
<a:fontScheme name="OTF">
<a:majorFont><a:latin typeface="Segoe UI"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont>
<a:minorFont><a:latin typeface="Segoe UI"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont>
</a:fontScheme>
<a:fmtScheme name="OTF">
<a:fillStyleLst>
<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>
<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>
<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>
</a:fillStyleLst>
<a:lnStyleLst>
<a:ln w="6350"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:prstDash val="solid"/></a:ln>
<a:ln w="12700"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:prstDash val="solid"/></a:ln>
<a:ln w="19050"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:prstDash val="solid"/></a:ln>
</a:lnStyleLst>
<a:effectStyleLst>
<a:effectStyle><a:effectLst/></a:effectStyle>
<a:effectStyle><a:effectLst/></a:effectStyle>
<a:effectStyle><a:effectLst/></a:effectStyle>
</a:effectStyleLst>
<a:bgFillStyleLst>
<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>
<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>
<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>
</a:bgFillStyleLst>
</a:fmtScheme>
</a:themeElements><a:objectDefaults/><a:extraClrSchemeLst/></a:theme>"""

EMPTY_TREE = (
    '<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
    '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
    '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr></p:spTree>'
)

SLIDE_MASTER = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<p:sldMaster xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
    'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
    f'<p:cSld><p:bg><p:bgPr><a:solidFill><a:srgbClr val="{BG}"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
    f"{EMPTY_TREE}</p:cSld>"
    '<p:clrMap bg1="dk1" tx1="lt1" bg2="dk2" tx2="lt2" accent1="accent1" accent2="accent2" '
    'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
    '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>'
    "</p:sldMaster>"
)

SLIDE_LAYOUT = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<p:sldLayout xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
    'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
    'type="blank" preserve="1">'
    f'<p:cSld name="Blank">{EMPTY_TREE}</p:cSld>'
    "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>"
)

MASTER_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>
</Relationships>"""

LAYOUT_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>
</Relationships>"""

SLIDE_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>
</Relationships>"""


def build(
    output: Path,
    deck: list[Slide] | None = None,
    title: str = "Agentic AI on Open Table Format metadata - v1.0",
    subject: str = "Frozen design baseline",
) -> None:
    deck = DECK if deck is None else deck
    total = len(deck)
    slide_ids = "".join(
        f'<p:sldId id="{256 + i}" r:id="rId{i + 2}"/>' for i in range(total)
    )
    presentation = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" saveSubsetFonts="1">'
        '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        f"<p:sldIdLst>{slide_ids}</p:sldIdLst>"
        f'<p:sldSz cx="{SLIDE_W}" cy="{SLIDE_H}"/>'
        f'<p:notesSz cx="{SLIDE_H}" cy="{SLIDE_W}"/>'
        "</p:presentation>"
    )

    rels = [
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
        'relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>'
    ]
    rels += [
        f'<Relationship Id="rId{i + 2}" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
        f'relationships/slide" Target="slides/slide{i + 1}.xml"/>'
        for i in range(total)
    ]
    rels.append(
        f'<Relationship Id="rId{total + 2}" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
        'relationships/theme" Target="theme/theme1.xml"/>'
    )
    presentation_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + "".join(rels)
        + "</Relationships>"
    )

    slide_overrides = "\n".join(
        f'<Override PartName="/ppt/slides/slide{i + 1}.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
        for i in range(total)
    )

    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", CONTENT_TYPES.format(slide_overrides=slide_overrides))
        zf.writestr("_rels/.rels", ROOT_RELS)
        zf.writestr("docProps/core.xml", CORE_XML.format(title=escape(title), subject=escape(subject)))
        zf.writestr("docProps/app.xml", APP_XML.format(count=total))
        zf.writestr("ppt/presentation.xml", presentation)
        zf.writestr("ppt/_rels/presentation.xml.rels", presentation_rels)
        zf.writestr("ppt/slideMasters/slideMaster1.xml", SLIDE_MASTER)
        zf.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", MASTER_RELS)
        zf.writestr("ppt/slideLayouts/slideLayout1.xml", SLIDE_LAYOUT)
        zf.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels", LAYOUT_RELS)
        zf.writestr("ppt/theme/theme1.xml", THEME_XML)
        for i, slide in enumerate(deck, start=1):
            zf.writestr(f"ppt/slides/slide{i}.xml", render_slide(slide, i, total))
            zf.writestr(f"ppt/slides/_rels/slide{i}.xml.rels", SLIDE_RELS)


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "otf-agentic-sql-v1.pptx"
    build(target)
    print(f"wrote {target} ({len(DECK)} slides)")
