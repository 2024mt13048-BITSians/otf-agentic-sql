#!/usr/bin/env python3
"""Build the progress deck: .pptx + self-contained .html.

Ten slides, refreshed 2026-11-04 for project close: phases 0–6b done.
E1 expected answer is Books on both TINY and SF1-scale (checked by per-scale fingerprint).

Usage:
  python3 slides/build_phase03.py
  python3 slides/build_phase03.py out.pptx
"""

from __future__ import annotations

import sys
from html import escape
from pathlib import Path

from build_pptx import (
    ACCENT,
    ACCENT_2,
    WARN,
    Card,
    DesignDiagram,
    FlowDiagram,
    Node,
    Slide,
    build,
)

LIVE_MATRIX_LINE = "E8 strict pass; E2–E7 run model SQL safely but miss golden answers"
TEST_GATE_LINE = "make test — 189 passed"

DECK: list[Slide] = [
    Slide(
        eyebrow="CLOSING REVIEW · 2026-11-04",
        title="Ask the mart in plain language. SQL stays grounded and safe.",
        footer="Idea, objective, and scope",
        lede=(
            "A retail analyst asks for an outcome — margin, same-store sales, "
            "promo lift — and the system writes SQL from Iceberg metadata and "
            "an owner glossary, runs it on DuckDB, and explains the result. "
            "Reads are the default. A write happens only after a preview and "
            "an explicit confirm on an allow-listed column."
        ),
        chips="Phases 0–6b done  ·  E1–E8 + N1–N8 green without Ollama  ·  live Ollama run recorded",
        left_width=6.2,
        left=[
            Card(
                "Objective",
                [
                    "Prove open-table metadata can ground trustworthy SQL for warehouse questions",
                    "User states the decision they need; they do not learn the schema",
                    "Mutation is safe by default: preview, confirm, allow-list, keyed predicate",
                    "On-prem path only: Iceberg, DuckDB, Postgres, host Ollama — no cloud LLM",
                ],
                accent=ACCENT,
            ),
        ],
        right=[
            Card(
                "Scope of this POC",
                [
                    "In: retail mart, scenarios E1–E8, confirm-gated promo status, chat on the API",
                    "Out: multi-tenant isolation, Delta/Hudi, Trino, live customer data",
                    "Postgres stores glossary, sessions, tokens, and audit — not the sales rows",
                    "DuckDB runs the SQL against Iceberg files in MinIO",
                ],
            ),
        ],
        flow=FlowDiagram(
            "Flow · question to answer",
            [
                Node("Ask", "analyst"),
                Node("Glossary", "meaning"),
                Node("SQL", "grounded"),
                Node("Policy", "fail closed"),
                Node("DuckDB", "executes"),
                Node("Answer", "rows"),
            ],
        ),
        design=DesignDiagram(
            "Design · planes",
            [
                [Node("Chat UI", "conversation"), Node("Control API", "sessions")],
                [Node("Agent", "tools"), Node("Policy", "sqlglot", "accent2")],
                [Node("DuckDB", "truth"), Node("Iceberg", "MinIO"), Node("Postgres", "audit")],
            ],
        ),
    ),
    Slide(
        eyebrow="2 · ROADMAP",
        title="All phases, 0 through 6b, are in. The POC is closed.",
        footer="Roadmap",
        left=[
            Card(
                "Done",
                [
                    "Phase 0 — Local runtime: Postgres, MinIO, repo layout, Makefile",
                    "Phase 1 — SF1-scale Iceberg mart, catalog, golden SQL E1–E8",
                    "Phase 2 — Sessions, audit, glossary, single-use confirm tokens",
                    "Phase 3 — Fail-closed SQL policy and DuckDB execution with snapshots",
                    "Phase 4 — Glossary and catalog embeddings in pgvector",
                    "Phase 5 and 5.9 — Agent, chat API, merge gate green without Ollama",
                    "Phase 6a (1 Nov) — bound tokens, dry-run counts, undo via confirm, real SQL path",
                    "Phase 6b (4 Nov) — E1–E8 + N1–N8 conversations, live Ollama run, doctor, demo reset, metrics",
                ],
                accent=ACCENT,
            ),
        ],
        right=[
            Card(
                "Next (v1.1 candidates, not committed)",
                [
                    "Snapshot diff and freshness questions (\"what changed since yesterday?\")",
                    "Per-turn trace for replay and permalinks",
                    "Real auth in place of the demo X-Role header; GPU host for faster turns",
                ],
                accent=WARN,
            ),
            Card(
                "Why 0–3 stayed first",
                [
                    "The agent calls a policy that already denies unsafe SQL",
                    "Chat does not run a write; only the confirm endpoint does",
                ],
                accent=ACCENT_2,
            ),
        ],
        flow=FlowDiagram(
            "Flow · build order",
            [
                Node("0–3", "foundation"),
                Node("4", "retrieval"),
                Node("5", "agent"),
                Node("5.9", "green gate"),
                Node("6a", "harden", "accent"),
                Node("6b", "eval + demo", "accent2"),
            ],
        ),
        design=DesignDiagram(
            "Design · what each phase owns",
            [
                [Node("0 Runtime", "compose"), Node("1 Mart", "Iceberg"), Node("2 Control", "Postgres")],
                [Node("3 Policy", "sqlglot"), Node("4 Vectors", "pgvector"), Node("5 Agent", "API + UI")],
                [Node("6a done", "token, dry-run, undo", "accent"), Node("6b done", "E1–E8, N1–N8, Ollama", "accent2")],
            ],
        ),
    ),
    Slide(
        eyebrow="3 · PHASE 0 — WHAT WE BUILT",
        title="A one-machine stack the later phases run on",
        footer="Phase 0",
        left=[
            Card(
                "Repo and contracts",
                [
                    "Package layout: apps, services, warehouse, eval, contracts, deploy",
                    "Services reserved up front: catalog, control store, policy, execution, semantic, agent, API",
                    ".env.example holds config keys; no secrets in git",
                    "Makefile: lint, test, compose, migrate, seed, query, embed, eval-mock, golden-check",
                    "Pytest smoke plus a GitHub Actions compile/test workflow",
                ],
            ),
        ],
        right=[
            Card(
                "What we brought up",
                [
                    "docker compose: Postgres 16 with pgvector, MinIO for Iceberg files",
                    "Images from pgvector and quay.io/minio; both health-checked",
                    "Ollama stays on the host (not in Compose) for the later model phases",
                    "Runbook: docs/runbooks/llm-local.md for the host URL",
                    "Verified: compose config OK; otf-postgres and otf-minio healthy",
                ],
                accent=ACCENT,
            ),
        ],
        flow=FlowDiagram(
            "Flow · bring-up",
            [
                Node("Repo", "packages"),
                Node("compose-up", "docker"),
                Node("Postgres", "healthy"),
                Node("MinIO", "healthy"),
                Node("make test", "smoke"),
            ],
        ),
        design=DesignDiagram(
            "Design · one machine",
            [
                [Node("Host", "Makefile, pytest, Ollama later")],
                [Node("Postgres 16", "pgvector, control DB", "accent"), Node("MinIO", "Iceberg files", "accent2")],
                [Node("Reserved services", "catalog, policy, agent, API", "muted")],
            ],
        ),
    ),
    Slide(
        eyebrow="4 · PHASE 1 — WHAT WE LOADED",
        title="SF1-scale retail mart on Iceberg",
        footer="Phase 1",
        left=[
            Card(
                "Large dataset",
                [
                    "TPC-DS SF1 volumes, business table names (not cryptic TPC-DS names)",
                    "fact_store_sales — 2,880,404 rows",
                    "fact_store_returns — 287,514 rows",
                    "fact_inventory — 2,000,000 rows (capped from ~11M so a laptop can hold it)",
                    "Dimensions: 102,000 customers, 18,000 items, 50 stores, 10 warehouses, 300 promos",
                ],
                accent=ACCENT,
            ),
            Card(
                "How it landed",
                [
                    "Official DuckDB tpcds generator was blocked on this network (HTTP 403)",
                    "make seed-sf1 wrote an SF1-scale synthetic mart at those volumes",
                    "4 Nov: keys hashed so store, item and day no longer move in lock-step",
                    "Built-in structure: late-opening stores, December-only new customers, low-margin Books",
                    "Parquet committed as Iceberg tables on MinIO",
                ],
                accent=ACCENT_2,
            ),
        ],
        right=[
            Card(
                "What sits beside the data",
                [
                    "warehouse/sql/mart.sql and warehouse/docs/column-dictionary.md",
                    "Owner glossary and write allow-list as JSON sidecars",
                    "Catalog service: list tables, describe, Iceberg snapshots",
                    "Golden SQL for E1–E8 under eval/golden/, runnable with no language model",
                    "E1 answer: Books is the worst margin on both TINY and SF1-scale (≈33% vs ≈50%)",
                    "Checked by fingerprint in eval/golden/expected/, not a hard-coded category",
                ],
            ),
        ],
        flow=FlowDiagram(
            "Flow · load path",
            [
                Node("SF1", "volumes"),
                Node("Parquet", "generate"),
                Node("Iceberg", "commit"),
                Node("Catalog", "describe"),
                Node("Golden", "E1–E8"),
            ],
        ),
        design=DesignDiagram(
            "Design · mart on MinIO",
            [
                [
                    Node("sales", "2.88M"),
                    Node("returns", "288k"),
                    Node("inventory", "2.0M"),
                ],
                [
                    Node("customers", "102k", "accent2"),
                    Node("items", "18k", "accent2"),
                    Node("stores", "50", "accent2"),
                    Node("promos", "300", "accent2"),
                ],
                [Node("Glossary", "JSON"), Node("Allow-list", "JSON"), Node("Dictionary", "columns")],
            ],
        ),
    ),
    Slide(
        eyebrow="5 · PHASE 2 — WHAT WE BUILT",
        title="Control plane: who asked, what ran, what was confirmed",
        footer="Phase 2",
        left=[
            Card(
                "Postgres schema (001_init.sql)",
                [
                    "sessions — tenant, user, working set of tables and assumptions",
                    "messages — user, assistant, and tool turns on a session",
                    "audit_log — read, write, restore; SQL text, row count, snapshot ids",
                    "confirm_tokens — HMAC hash, single use, TTL, tied to a preview hash",
                    "glossary_terms and write_allow_list loaded from the warehouse sidecars",
                    "semantic_chunks holds glossary and catalog embeddings, never fact rows",
                    "Session rows persist; they are history, not a count of live users",
                ],
            ),
        ],
        right=[
            Card(
                "What we ran",
                [
                    "make migrate applied the schema on otf-postgres",
                    "make seed-control loaded glossary terms and the write allow-list",
                    "Every table carries tenant_id so a later tenant wall is a filter, not a rewrite",
                    "tests/test_control_store.py: session round-trip passes",
                    "Reusing a confirm token raises TokenConflictError (HTTP 409)",
                ],
                accent=ACCENT,
            ),
        ],
        flow=FlowDiagram(
            "Flow · control setup",
            [
                Node("migrate", "001_init"),
                Node("seed", "glossary"),
                Node("Session", "working set"),
                Node("Token", "single use"),
                Node("Audit", "snapshot ids"),
            ],
        ),
        design=DesignDiagram(
            "Design · Postgres tables",
            [
                [Node("sessions", "tenant, user"), Node("messages", "user, tool")],
                [Node("audit_log", "read, write, restore"), Node("confirm_tokens", "HMAC, TTL")],
                [Node("glossary_terms", "owner defs"), Node("write_allow_list", "columns"), Node("semantic_chunks", "vectors", "muted")],
            ],
        ),
    ),
    Slide(
        eyebrow="6 · PHASE 3 — WHAT WE BUILT",
        title="Policy decides. DuckDB only runs what policy allows.",
        footer="Phase 3",
        left=[
            Card(
                "Fail-closed rules (sqlglot)",
                [
                    "DDL denied (DROP and friends never reach the engine)",
                    "UPDATE WHERE must be AND-only, with one promo_id = literal (OR no longer slips through)",
                    "SELECT missing a LIMIT gets one injected; READ_TIMEOUT_SEC is enforced",
                    "SUM(on_hand_qty) denied through aliases and CTEs — inventory is semi-additive",
                    "Writes only on the allow-list, and only draft to approved on promo_id",
                ],
            ),
        ],
        right=[
            Card(
                "Executor and the path we exercised",
                [
                    "duckdb_exec: read, explain, write, rollback_table",
                    "A successful write returns before and after Iceberg snapshot ids",
                    "scripts/query_mart.py runs a scenario or an ad-hoc SELECT through policy",
                    "E8 preview on the mart: promo 17, Winter Clearance, status draft",
                    "Test path: approve that promo, then roll the table back to the prior snapshot",
                    "Deny cases and the E8 write/rollback test are green",
                ],
                accent=ACCENT,
            ),
        ],
        flow=FlowDiagram(
            "Flow · statement path",
            [
                Node("SQL", "in"),
                Node("sqlglot", "parse"),
                Node("Allow", "or deny", "accent2"),
                Node("DuckDB", "run"),
                Node("Snapshot", "before / after"),
            ],
        ),
        design=DesignDiagram(
            "Design · gate then engine",
            [
                [
                    Node("Deny DDL", "DROP", "warn"),
                    Node("Deny open UPDATE", "no key", "warn"),
                    Node("Deny SUM stock", "semi-additive", "warn"),
                ],
                [Node("Inject LIMIT", "reads"), Node("Allow-list", "draft to approved", "accent")],
                [Node("read", "explain"), Node("write", "commit"), Node("rollback", "prior snapshot")],
            ],
        ),
    ),
    Slide(
        eyebrow="7 · SCENARIOS",
        title="E1–E8 are the questions the mart has to answer",
        footer="Scenarios",
        left=[
            Card(
                "Reads",
                [
                    "E1 — Which categories hurt margin in fiscal Q3 2001",
                    "E2 — Same-store sales, East, fiscal 2001 vs 2000 by week",
                    "E3 — Holiday promo vs non-promo in Electronics",
                    "E4 — East return rate, last 90 days as of 2001-12-31",
                    "E5 — Weeks of supply for Electronics by region (no summed inventory)",
                    "E6 — New vs returning customers, December 2001, by channel",
                    "E7 — Brand revenue on markdown in fiscal Q4 2001",
                ],
            ),
        ],
        right=[
            Card(
                "The one write",
                [
                    "E8 — Approve Winter Clearance (promo 17) from draft to approved",
                    "Preview first; confirm token; then the update",
                    "Audit stores both snapshot ids; \"undo that\" previews a restore, confirm puts the draft back",
                ],
                accent=ACCENT,
            ),
            Card(
                "What “correct” means",
                [
                    "Fiscal calendar, not calendar quarter, when the user said fiscal",
                    "Margin comes from the glossary, not a formula the model invents",
                    "One clarification first: fiscal period, as-of date, or which promotion",
                    "Acceptance is the golden fingerprint for the seeded scale (E1: Books on both)",
                ],
                accent=ACCENT_2,
            ),
        ],
        flow=FlowDiagram(
            "Flow · read question",
            [
                Node("Question", "E1–E7"),
                Node("Clarify", "once"),
                Node("SQL", "model or glossary"),
                Node("Policy", "validate"),
                Node("DuckDB", "Iceberg"),
                Node("Rows", "fingerprint"),
            ],
        ),
        design=DesignDiagram(
            "Design · read vs the one write",
            [
                [Node("E1–E7", "SELECT only", "accent")],
                [
                    Node("Preview", "promo 17"),
                    Node("Confirm", "token"),
                    Node("UPDATE", "draft to approved", "accent2"),
                ],
                [Node("Audit", "both snapshot ids"), Node("Rollback", "restores draft", "accent2")],
            ],
        ),
    ),
    Slide(
        eyebrow="8 · ARCHITECTURE AT CLOSE",
        title="Warehouse, control plane, retrieval, agent, and operations are all live.",
        footer="Architecture",
        left_width=6.3,
        left=[
            Card(
                "Live today",
                [
                    "Warehouse — SF1 Iceberg on MinIO; DuckDB loads only the tables a query reads",
                    "Control plane — sessions, audit, bound confirm tokens, glossary, allow-list in Postgres",
                    "Policy — sqlglot AST, fail closed; glossary SQL fragments validated too",
                    "Retrieval — vector search over glossary and catalog cards, never fact rows",
                    "Agent — qwen3-coder on host Ollama writes SQL; policy and catalog validate it",
                    "Operations — make doctor, make demo-reset, /v1/metrics, JSON event logs",
                ],
                accent=ACCENT,
            ),
        ],
        right=[
            Card(
                "Known limits (by design for a POC)",
                [
                    "execute_write is not a model tool — only POST /confirm and /restore change data",
                    "Owner role is a demo header (X-Role), not real authentication",
                    "CPU-only host: a live agent turn takes 1–3 minutes",
                    "Metrics are in-process and reset on restart (single API worker)",
                ],
                accent=WARN,
            ),
            Card(
                "Rule that does not change",
                [
                    "Meaning comes from the glossary. Truth comes from the query engine.",
                    "Safety checks are code and tests. They do not depend on the model.",
                ],
                accent=ACCENT_2,
            ),
        ],
        flow=FlowDiagram(
            "Flow · request path",
            [
                Node("User", "chat"),
                Node("API", "/v1"),
                Node("Agent", "tools"),
                Node("Policy", "gate"),
                Node("DuckDB", "query"),
                Node("Iceberg", "files"),
            ],
        ),
        design=DesignDiagram(
            "Design · live components",
            [
                [Node("Chat UI", "HTMX"), Node("Control API", "FastAPI"), Node("Ollama", "qwen3-coder", "accent2")],
                [Node("Agent", "no execute_write"), Node("Semantic", "pgvector", "accent2"), Node("Policy", "sqlglot")],
                [Node("DuckDB", "executor"), Node("Iceberg", "MinIO"), Node("Postgres", "control")],
            ],
        ),
    ),
    Slide(
        eyebrow="9 · EVIDENCE AT CLOSE",
        title="What actually ran on this machine",
        footer="Execution summary",
        left=[
            Card(
                "Stack",
                [
                    "make compose-up — otf-postgres and otf-minio up and healthy",
                    "make seed-sf1 — ~5.2M rows on Iceberg, decorrelated generator",
                    "make doctor — Postgres, MinIO, mart, goldens, index, Ollama all checked",
                ],
            ),
            Card(
                "Live Ollama (qwen3-coder:30b, CPU)",
                [
                    "E1 strict pass: clarify asked, model-written SQL, 2/2 fingerprints",
                    "About 3 minutes per turn on this host (prompt processing ~40 tok/s)",
                    LIVE_MATRIX_LINE,
                ],
                accent=ACCENT_2,
            ),
        ],
        right=[
            Card(
                "Gates (Ollama stopped, mock model)",
                [
                    TEST_GATE_LINE,
                    "E1–E8 scripted conversations and N1–N8 negatives — pass",
                    "Demo runbook replayed as a test — pass",
                    "make golden-check — TINY and SF1 fingerprints match",
                ],
                accent=ACCENT,
            ),
            Card(
                "Operator surface",
                [
                    "docs/runbooks/demo-script.md, query-mart.md, llm-local.md",
                    "make doctor, make demo-reset, make eval-local",
                    "GET /v1/metrics and one JSON log line per turn",
                ],
            ),
        ],
        flow=FlowDiagram(
            "Flow · what we ran",
            [
                Node("compose", "up"),
                Node("seed-sf1", "Iceberg"),
                Node("doctor", "green"),
                Node("make test", "pytest"),
                Node("eval-mock", "E1–E8, N1–N8"),
                Node("eval-local", "Ollama", "accent2"),
            ],
        ),
        design=DesignDiagram(
            "Design · evidence",
            [
                [Node("MinIO", "healthy", "accent"), Node("Postgres", "healthy", "accent")],
                [Node("E1 live", "Books, 2/2", "accent2"), Node("E8", "confirm + undo", "accent")],
                [Node("Negatives", "N1–N8 denied"), Node("Golden", "TINY + SF1", "accent")],
            ],
        ),
    ),
    Slide(
        eyebrow="10 · CLOSURE AND NEXT STEPS",
        title="All planned phases are done; v1.1 is a list of candidates, not commitments.",
        footer="Closure",
        left=[
            Card(
                "Phase 6a — done 1 Nov",
                [
                    "Dry-run row count and pre-image hash before a write commits",
                    "Confirm token bound to session, tenant, and purpose",
                    "Promotion resolved from the utterance; restore needs preview and confirm",
                    "Tool history replayed, working set filled, every read audited",
                ],
                accent=ACCENT,
            ),
            Card(
                "Phase 6b — done 4 Nov",
                [
                    "E1–E8 conversations and N1–N8 negatives in the mock gate",
                    "make eval-local matrix on live Ollama, recorded in eval/reports/",
                    "make doctor, make demo-reset, metrics, and the manager demo script",
                ],
                accent=ACCENT,
            ),
        ],
        right=[
            Card(
                "What the demo shows",
                [
                    "E1: clarify, then margin by category from Iceberg — Books is lowest",
                    "E5: inventory SUM refused, AVG at one date explained",
                    "E8: Winter Clearance preview, confirm, snapshot ids, then undo",
                ],
                accent=ACCENT_2,
            ),
            Card(
                "v1.1 candidates",
                [
                    "E2–E7 live quality: inject glossary hits and sample values every turn",
                    "Real authentication instead of the X-Role demo header",
                    "GPU or a smaller model to bring live turns under 30 seconds",
                    "Snapshot diff (E11) and freshness (E12) scenarios",
                    "Per-turn trace replay; git history and per-phase tags",
                ],
                accent=WARN,
            ),
        ],
        flow=FlowDiagram(
            "Flow · delivered path",
            [
                Node("0–3", "data + policy", "accent"),
                Node("4–5", "semantic + agent", "accent"),
                Node("5.9", "honesty", "accent"),
                Node("6a", "write safety", "accent"),
                Node("6b", "eval + demo", "accent2"),
                Node("v1.1", "candidates", "warn"),
            ],
        ),
        design=DesignDiagram(
            "Design · phase status",
            [
                [Node("Phases 0–5.9", "done", "accent")],
                [Node("6a + 6b", "done 1 and 4 Nov", "accent")],
                [Node("v1.1", "not committed", "warn")],
            ],
        ),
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
border-radius:14px;padding:40px 52px 28px;display:flex;flex-direction:column;position:relative}
.eyebrow{color:var(--accent);font-weight:700;font-size:13px;letter-spacing:.08em}
h1{color:var(--ink);font-size:30px;line-height:1.12;margin:8px 0 0}
h2{color:var(--ink);font-size:24px;line-height:1.15;margin:6px 0 0}
.lede{font-size:15px;line-height:1.4;margin-top:8px;max-width:78ch}
.chips{color:var(--accent2);font-weight:600;font-size:13px;margin-top:8px}
.diagrams{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:12px}
.panel{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:8px 10px 10px}
.dtitle{font-size:12px;font-weight:700;letter-spacing:.04em;margin-bottom:8px}
.panel.flow .dtitle{color:var(--accent)}
.panel.design .dtitle{color:var(--accent2)}
.flow{display:flex;align-items:stretch;gap:4px}
.node{flex:1;background:#10182E;border:1px solid var(--accent);border-radius:8px;
padding:6px 4px;text-align:center;min-width:0}
.node b{display:block;font-size:12px;color:var(--accent);font-weight:700}
.node span{display:block;font-size:10px;color:var(--muted);margin-top:2px}
.node.accent2{border-color:var(--accent2)} .node.accent2 b{color:var(--accent2)}
.node.warn{border-color:var(--warn)} .node.warn b{color:var(--warn)}
.node.muted{border-color:var(--muted)} .node.muted b{color:var(--muted)}
.arrow{align-self:center;color:var(--accent);font-size:14px;flex:0 0 auto}
.drow{display:flex;gap:6px;margin-top:6px}
.drow .node{padding:7px 6px}
.cols{display:grid;grid-template-columns:var(--split,1fr 1fr);gap:12px;margin-top:12px;flex:1}
.col{display:flex;flex-direction:column;gap:12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;
padding:14px 16px 14px 18px;border-left:4px solid var(--accent2)}
.card.accent{border-left-color:var(--accent)}
.card.warn{border-left-color:var(--warn)}
.card h3{margin:0 0 6px;font-size:16px;color:var(--accent2)}
.card.accent h3{color:var(--accent)}
.card.warn h3{color:var(--warn)}
.card ul{margin:0;padding-left:18px}
.card li{margin:2px 0;font-size:13px}
.foot{display:flex;justify-content:space-between;color:var(--muted);font-size:13px;
margin-top:14px;border-top:1px solid var(--line);padding-top:8px}
@media print{
body{background:#fff;padding:0}
.deck{gap:0;padding:0}
.slide{width:1280px;height:720px;min-height:720px;border:0;border-radius:0;page-break-after:always;overflow:hidden}
@page{size:1280px 720px;margin:0}
}
"""


def card_html(card: Card) -> str:
    cls = {ACCENT: "card accent", WARN: "card warn"}.get(card.accent, "card")
    items = "".join(f"<li>{escape(b)}</li>" for b in card.bullets)
    return f'<div class="{cls}"><h3>{escape(card.heading)}</h3><ul>{items}</ul></div>'


def node_html(node: Node) -> str:
    detail = f"<span>{escape(node.detail)}</span>" if node.detail else ""
    tone = node.tone if node.tone in {"accent", "accent2", "warn", "muted"} else "accent"
    cls = "node" if tone == "accent" else f"node {tone}"
    return f'<div class="{cls}"><b>{escape(node.label)}</b>{detail}</div>'


def diagrams_html(slide: Slide) -> str:
    if not slide.flow and not slide.design:
        return ""
    parts = ['<div class="diagrams">']
    if slide.flow:
        bits = []
        for i, node in enumerate(slide.flow.nodes):
            if i:
                bits.append('<div class="arrow">→</div>')
            bits.append(node_html(node))
        parts.append(
            f'<div class="panel flow"><div class="dtitle">{escape(slide.flow.title)}</div>'
            f'<div class="flow">{"".join(bits)}</div></div>'
        )
    if slide.design:
        rows = []
        for row in slide.design.rows:
            rows.append(f'<div class="drow">{"".join(node_html(n) for n in row)}</div>')
        parts.append(
            f'<div class="panel design"><div class="dtitle">{escape(slide.design.title)}</div>'
            f'{"".join(rows)}</div>'
        )
    parts.append("</div>")
    return "".join(parts)


def slide_html(slide: Slide, number: int, total: int) -> str:
    parts = [f'<section class="slide"><div class="eyebrow">{escape(slide.eyebrow)}</div>']
    heading = "h1" if number == 1 else "h2"
    parts.append(f"<{heading}>{escape(slide.title)}</{heading}>")
    if slide.lede:
        parts.append(f'<p class="lede">{escape(slide.lede)}</p>')
    if slide.chips:
        parts.append(f'<div class="chips">{escape(slide.chips)}</div>')
    parts.append(diagrams_html(slide))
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
        "<title>OTF Agentic SQL — closing review 2026-11-04</title>\n"
        f"<style>{CSS}</style>\n</head>\n<body>\n"
        f'<div class="deck">\n{slides}\n</div>\n</body>\n</html>\n',
        encoding="utf-8",
    )


if __name__ == "__main__":
    here = Path(__file__).parent
    pptx = Path(sys.argv[1]) if len(sys.argv) > 1 else here / "phase-0-3-progress.pptx"
    build(
        pptx,
        deck=DECK,
        title="OTF Agentic SQL - closing review 2026-11-04",
        subject="Phases 0-6b done; project closed",
    )
    html = pptx.with_suffix(".html")
    build_html(html)
    print(f"wrote {pptx} and {html} ({len(DECK)} slides)")
