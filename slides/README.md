# Decks

Three decks live here:

| Deck | Audience | Build |
|------|----------|-------|
| **v1.0 outline** (7 slides) | Technical walkthrough of the design baseline | `build_pptx.py` + `index.html` |
| **Pet project review** (6 slides) | Manager update: objectives, methodology, progress, future work | `build_ppr.py` |
| **Phase 0–3 progress** (10 slides) | Implementation through policy+execution; phases 4–5 planned | `build_phase03.py` |

---

## v1.0 outline deck

Seven slides covering the full v1.0 outline, with two enterprise scenarios shown in depth:
**S3 retail merchandising** (star schema, SCD2, semi-additive measures) and
**S7 warehouse operations** (freshness SLA, data quality, lineage, expiring waiver write).

| Slide | Content |
|-------|---------|
| 1 | Title and thesis — OTF metadata as a permission-aware grounding layer |
| 2 | Problem (outcomes, not schemas) and the five locked v1 decisions |
| 3 | Mental model — OTF is a metadata protocol; who owns which layer |
| 4 | Four-plane architecture, the RAG/engine boundary, and the write protocol |
| 5 | Scenario S3 — retail merchandising margin and markdown |
| 6 | Scenario S7 — warehouse operations trust check |
| 7 | MVP path, evaluation metrics, and the v1.1 open list |

## Browser deck

Open [`index.html`](index.html) in any browser — no build step, no network, single file.

- `←` `→` or space to navigate, click left third to go back
- `F` fullscreen, `P` print
- Print to PDF gives one page per slide at 1280×720

## PowerPoint

`otf-agentic-sql-v1.pptx` is checked in and can be regenerated:

```bash
python3 slides/build_pptx.py            # writes slides/otf-agentic-sql-v1.pptx
python3 slides/build_pptx.py out.pptx   # or a path of your choice
```

`build_pptx.py` assembles the OOXML package with the standard library only, because
`python-pptx` cannot be installed here (PEP 668 externally-managed environment). Slide content
lives in the `DECK` list at the top of the file; card heights are estimated and body text is
auto-fitted per column, so edits reflow without manual nudging.

If you would rather use `python-pptx`, install it in a virtualenv (`apt install python3.12-venv`
first) and the deck content in `DECK` can be reused as-is.

Per [ADR 0002](../decisions/0002-freeze-v1.md), the deck and the documents change together —
`index.html` and `build_pptx.py` carry the same content and must be edited in the same change.

---

## Pet project review deck

Six slides on the outline a manager asked for: objectives and scope, methodology adopted,
progress and key findings, future work. Status is stated honestly as design-stage — baseline
frozen, implementation not started.

| Slide | Content |
|-------|---------|
| 1 | Title and one-paragraph framing |
| 2 | Objectives, success criteria, in scope / out of scope |
| 3 | Methodology — decisions first, scenarios as the specification, design before code |
| 4 | Progress — artefacts completed, next artefact, what is deliberately not built |
| 5 | Key findings — what the design work surfaced, including operational findings |
| 6 | Future work — near term, then, open questions |

```bash
python3 slides/build_ppr.py             # writes ppr-pet-project.pptx and ppr-pet-project.html
python3 slides/build_ppr.py out.pptx    # .html is written alongside
```

Content lives once in the `DECK` list in `build_ppr.py` and is rendered to **both** PowerPoint
and a self-contained HTML page, so the two cannot drift. The HTML is a plain scrolling deck
(print to PDF gives one page per slide at 1280×720); it has no keyboard navigation, unlike
`index.html`.

`build_ppr.py` imports the geometry, palette, and OOXML packaging from `build_pptx.py`. The
v1.0 deck output is unchanged by that sharing — regenerating it produces byte-identical parts.
This deck is **outside** the ADR 0002 frozen set, so it can be edited freely for an audience
without touching the baseline.

---

## Phase 0–3 progress deck

Ten slides. The opening states the idea, objective, and scope. The roadmap
covers Phases 0–3 in detail and only names Phases 4–5 as not yet done.
Phase 1 describes the SF1-scale mart only.

| Slide | Content |
|-------|---------|
| 1 | Idea, objective, and scope |
| 2 | Roadmap — Phases 0–3 done; 4 and 5 planned |
| 3 | Phase 0 — runtime we stood up |
| 4 | Phase 1 — SF1-scale Iceberg mart |
| 5 | Phase 2 — control plane |
| 6 | Phase 3 — policy and DuckDB execution |
| 7 | Scenarios E1–E8 |
| 8 | Architecture so far |
| 9 | Execution summary |
| 10 | How Phases 4 and 5 will be built |

```bash
python3 slides/build_phase03.py
# writes slides/phase-0-3-progress.pptx and phase-0-3-progress.html
```

Open the HTML in a browser; print to PDF for one page per slide at 1280×720.
