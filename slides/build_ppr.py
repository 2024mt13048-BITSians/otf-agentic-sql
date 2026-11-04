#!/usr/bin/env python3
"""Build the pet-project progress review (PPR) deck: .pptx and a self-contained .html.

Content lives in DECK below and is rendered to both formats, so the two never drift.
Slide geometry, palette, and OOXML packaging are reused from build_pptx.py; this deck is
separate from the frozen v1.0 outline deck (ADR 0002), which it must not modify.

Usage:
  python3 slides/build_ppr.py             # writes ppr-pet-project.pptx + .html
  python3 slides/build_ppr.py out.pptx    # .pptx path of your choice (.html alongside)
"""

from __future__ import annotations

import sys
from html import escape
from pathlib import Path

from build_pptx import ACCENT, ACCENT_2, WARN, Card, Slide, build

OUTLINE = "Objectives and scope · Methodology adopted · Progress and key findings · Future work"

DECK: list[Slide] = [
    Slide(
        eyebrow="PET PROJECT REVIEW · DESIGN STAGE · 2026-08",
        title="Agentic AI on Open Table Format metadata",
        footer="Pet project review",
        lede=(
            "A conversational assistant over a data lake: it clarifies what you actually asked, "
            "generates SQL grounded in Iceberg metadata and an owner-curated glossary, executes a "
            "read (or a confirmed write), and explains the result. Personal lake first, built with "
            "the seams a multi-tenant service would need."
        ),
        chips=OUTLINE,
    ),
    Slide(
        eyebrow="1 · OBJECTIVES AND SCOPE",
        title="What this project is trying to prove",
        footer="Objectives and scope",
        left=[
            Card(
                "Objectives",
                [
                    "Show that open table format metadata can ground an agent well enough to write trustworthy SQL",
                    "Let a user ask for an outcome instead of learning a schema",
                    "Make data mutation safe by default: preview, explicit confirm, owner allow-list",
                    "Prove the loop on warehouse-grade questions, not just toy single-table lookups",
                ],
            ),
            Card(
                "Success criteria",
                [
                    "SQL validity and correct time windows on all seven scenarios",
                    "One high-leverage clarifying question, not five weak ones",
                    "Zero unbounded updates; every mutation audited to a snapshot id",
                ],
                accent=ACCENT,
            ),
        ],
        right=[
            Card(
                "In scope (v1)",
                [
                    "Single personal lake on Iceberg, tenant-shaped from day one",
                    "Read-heavy with a small set of confirm-gated write columns",
                    "Seven scenarios: four personal, three enterprise analytics",
                ],
            ),
            Card(
                "Out of scope (v1)",
                [
                    "Multi-tenant SaaS isolation, Delta and Hudi formats",
                    "Interactive engines such as Trino or StarRocks",
                    "Running data pipelines; the agent only flags a request",
                ],
                accent=WARN,
            ),
        ],
    ),
    Slide(
        eyebrow="2 · METHODOLOGY ADOPTED",
        title="Design decisions first, code second",
        footer="Methodology adopted",
        left_width=6.1,
        left=[
            Card(
                "How the work was sequenced",
                [
                    "Wrote the golden conversations before any architecture — the scenarios are the specification",
                    "Locked the contentious product choices as decision records: tenancy, mutability, latency posture, glossary ownership",
                    "Froze a named v1.0 baseline so reviewers cite a version instead of a moving document",
                    "Derived the component architecture, requirements scorecard, and phased plan from that baseline",
                    "Deferred implementation until a high-level design exists and is reviewed",
                ],
            )
        ],
        right=[
            Card(
                "Design principles applied",
                [
                    "Retrieval carries meaning; the query engine carries truth",
                    "Safety rules live in code, never in the model's judgement",
                    "Every gate is deterministic and testable without a language model",
                ],
                accent=ACCENT,
            ),
            Card(
                "Tooling",
                [
                    "Iceberg, DuckDB, Postgres, object storage — all runnable on one machine",
                    "Documents, decision records, and this deck versioned in the repository",
                ],
                accent=ACCENT_2,
            ),
        ],
    ),
    Slide(
        eyebrow="3a · PROGRESS",
        title="Where the project stands today",
        footer="Progress",
        chips="Status: design baseline complete and frozen · implementation not yet started",
        left_width=6.1,
        left=[
            Card(
                "Completed",
                [
                    "Product direction and freeze recorded as two decision records",
                    "Seven end-to-end scenarios written as an evaluation suite, with expected agent behaviour and anti-patterns per turn",
                    "Component architecture: four planes, boundary contracts, recovery paths, deployment modes",
                    "Requirements scorecard with stable identifiers, feature level and per component",
                    "Six-phase implementation plan, each phase with its own automated gate",
                    "A seven-slide outline deck for the technical story",
                ],
            )
        ],
        right=[
            Card(
                "Next artefact",
                [
                    "High-level design, generated from the architecture pack and reviewed before code",
                ],
                accent=ACCENT,
            ),
            Card(
                "Deliberately not built yet",
                [
                    "No connectors, no dataset, no user interface",
                    "Avoids writing code against a design that is still moving",
                ],
                accent=WARN,
            ),
        ],
    ),
    Slide(
        eyebrow="3b · KEY FINDINGS",
        title="What the design work actually surfaced",
        footer="Key findings",
        left_width=6.1,
        left=[
            Card(
                "Findings that changed the design",
                [
                    "The hard part is never SQL syntax — it is grain, fiscal calendars, point-in-time history, and freshness",
                    "Business meaning cannot be inferred from a schema; the data owner has to publish it, and the agent must consume rather than invent it",
                    "Write safety cannot be delegated to the model: allow-list, keyed predicate, and confirmation belong in server code",
                    "Table metadata gives cheap, reliable grounding; row data in a retrieval index only adds cost and staleness risk",
                    "Snapshot history turns 'why did this number change' and 'undo that' from hard problems into lookups",
                ],
            )
        ],
        right=[
            Card(
                "Operational findings",
                [
                    "Local versus cloud is not one switch: storage, engine, and model each move independently",
                    "On a laptop the model round-trip, not the query, dominates response time",
                    "Most correctness gates need no model at all, so continuous integration stays cheap and deterministic",
                ],
                accent=ACCENT,
            ),
        ],
    ),
    Slide(
        eyebrow="4 · FUTURE WORK",
        title="From baseline to a working assistant",
        footer="Future work",
        left=[
            Card(
                "Near term",
                [
                    "High-level design, then low-level design for contracts and schemas",
                    "Seed the demo warehouse and the catalog connector",
                    "Control plane: sessions, audit trail, single-use confirmation tokens",
                    "Policy gate and query execution, with the deny cases tested first",
                ],
            ),
            Card(
                "Then",
                [
                    "Glossary and hybrid retrieval",
                    "Agent loop, streaming interface, confirmation dialog",
                    "Automated scoring of all seven scenarios",
                ],
                accent=ACCENT_2,
            ),
        ],
        right=[
            Card(
                "Open questions",
                [
                    "How long to stay Iceberg-only before adding other formats",
                    "Whether a locally hosted model is good enough to be the default",
                    "How much of the multi-tenant story to prove before calling v1 done",
                ],
            ),
            Card(
                "If it earns further investment",
                [
                    "Multi-tenant isolation and a faster interactive engine",
                    "Attach to a real lake instead of a seeded demo warehouse",
                ],
                accent=ACCENT,
            ),
        ],
    ),
]

CSS = """
:root{--bg:#0B1020;--card:#141C33;--line:#26314F;--ink:#EEF2FF;--body:#D7E0F7;
--muted:#9AA8C7;--accent:#57D9C0;--accent2:#FFB86B;--warn:#FF7A90}
*{box-sizing:border-box}
body{margin:0;background:#05070f;color:var(--body);
font:16px/1.5 "Segoe UI",system-ui,-apple-system,sans-serif}
.deck{display:flex;flex-direction:column;align-items:center;gap:24px;padding:24px}
.slide{width:1280px;min-height:720px;background:var(--bg);border:1px solid var(--line);
border-radius:14px;padding:44px 56px;display:flex;flex-direction:column;position:relative}
.eyebrow{color:var(--accent);font-weight:700;font-size:14px;letter-spacing:.08em}
h1{color:var(--ink);font-size:46px;line-height:1.1;margin:14px 0 0}
h2{color:var(--ink);font-size:34px;line-height:1.15;margin:12px 0 0}
.lede{font-size:21px;line-height:1.5;margin-top:28px;max-width:56ch}
.chips{color:var(--accent2);font-weight:600;font-size:15px;margin-top:18px}
.cols{display:grid;grid-template-columns:var(--split,1fr 1fr);gap:20px;margin-top:26px;flex:1}
.col{display:flex;flex-direction:column;gap:16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;
padding:18px 20px 18px 22px;border-left:4px solid var(--accent2)}
.card.accent{border-left-color:var(--accent)}
.card.warn{border-left-color:var(--warn)}
.card h3{margin:0 0 10px;font-size:19px;color:var(--accent2)}
.card.accent h3{color:var(--accent)}
.card.warn h3{color:var(--warn)}
.card ul{margin:0;padding-left:20px}
.card li{margin:7px 0;font-size:15.5px}
.card p{margin:0;font-size:15.5px}
.foot{display:flex;justify-content:space-between;color:var(--muted);font-size:13px;
margin-top:22px;border-top:1px solid var(--line);padding-top:12px}
@media print{
body{background:#fff;padding:0}
.deck{gap:0;padding:0}
.slide{width:1280px;height:720px;border:0;border-radius:0;page-break-after:always}
@page{size:1280px 720px;margin:0}
}
"""


def card_html(card: Card) -> str:
    cls = {ACCENT: "card accent", WARN: "card warn"}.get(card.accent, "card")
    inner = ""
    if card.bullets:
        items = "".join(f"<li>{escape(b)}</li>" for b in card.bullets)
        inner += f"<ul>{items}</ul>"
    if card.body:
        inner += f"<p>{escape(card.body)}</p>"
    return f'<div class="{cls}"><h3>{escape(card.heading)}</h3>{inner}</div>'


def slide_html(slide: Slide, number: int, total: int) -> str:
    parts = [f'<section class="slide"><div class="eyebrow">{escape(slide.eyebrow)}</div>']
    heading = "h1" if number == 1 else "h2"
    parts.append(f"<{heading}>{escape(slide.title)}</{heading}>")
    if slide.lede:
        parts.append(f'<p class="lede">{escape(slide.lede)}</p>')
    if slide.chips:
        parts.append(f'<div class="chips">{escape(slide.chips)}</div>')
    if slide.left or slide.right:
        right_width = 12.63 - (0.7 + slide.left_width + 0.35)
        split = f"{slide.left_width:.2f}fr {right_width:.2f}fr"
        left = "".join(card_html(c) for c in slide.left)
        right = "".join(card_html(c) for c in slide.right)
        parts.append(
            f'<div class="cols" style="--split:{split}">'
            f'<div class="col">{left}</div><div class="col">{right}</div></div>'
        )
    parts.append(
        f'<div class="foot"><span>{escape(slide.footer)}</span>'
        f"<span>{number} / {total}</span></div></section>"
    )
    return "".join(parts)


def build_html(output: Path) -> None:
    total = len(DECK)
    slides = "\n".join(slide_html(s, i, total) for i, s in enumerate(DECK, start=1))
    output.write_text(
        "<!doctype html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        "<title>Agentic AI on OTF metadata — pet project review</title>\n"
        f"<style>{CSS}</style>\n</head>\n<body>\n"
        f'<div class="deck">\n{slides}\n</div>\n</body>\n</html>\n',
        encoding="utf-8",
    )


if __name__ == "__main__":
    here = Path(__file__).parent
    pptx = Path(sys.argv[1]) if len(sys.argv) > 1 else here / "ppr-pet-project.pptx"
    build(
        pptx,
        deck=DECK,
        title="Agentic AI on OTF metadata - pet project review",
        subject="Objectives, methodology, progress, future work",
    )
    html = pptx.with_suffix(".html")
    build_html(html)
    print(f"wrote {pptx} and {html} ({len(DECK)} slides)")
