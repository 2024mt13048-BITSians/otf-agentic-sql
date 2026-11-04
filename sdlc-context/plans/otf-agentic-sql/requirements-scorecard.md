# Requirements scorecard — otf-agentic-sql

**Feature slug:** `otf-agentic-sql`  
**Status:** Active for POC (manager-aligned 2026-09-03)  
**Product source:** [enterprise-retail-e1-e8.md](../../../scenarios/enterprise-retail-e1-e8.md), [ADR 0004](../../../decisions/0004-enterprise-data-poc.md), [ADR 0001](../../../decisions/0001-product-direction.md)  
**Archive:** [scenarios/README.md](../../../scenarios/README.md) (S1–S7 v1.0 freeze)

HLD/LLD **must link this file** and cite IDs — do not paste this body into design docs (AI-DESIGN DS-004).

IDs are stable. Add new IDs; do not reuse retired ones. Demoted IDs stay listed as **Could / archive**.

---

## Blackbox (feature-level)

| ID | Statement | Source | Priority |
|----|-----------|--------|----------|
| BB-01 | User states an outcome in natural language; the system returns grounded SQL results or a single high-leverage clarification — not a schema dump. | README thesis | Must |
| BB-02 | Default path is read-only `SELECT`. | ADR 0001 | Must |
| BB-03 | Writes require preview (before rows), explicit user confirm, owner allow-list, and a keyed predicate. No unbounded updates. No free-form DDL. | ADR 0001, write protocol | Must |
| BB-04 | Agent consumes data-owner glossary (synonyms, metrics, grain rules). It does not invent metric definitions in casual chat. | ADR 0001 | Must |
| BB-05 | Control plane uses `tenant_id` seams; no single-user forks in business logic (POC value `demo`). | ADR 0001 | Must |
| BB-06 | Iceberg is the only table format in this POC. | ADR 0003 | Must |
| BB-07 | Latency is not a hard SLO; UX shows progress stages. | ADR 0001 | Must |
| BB-08 | RAG holds semantics/discovery only — not wholesale row data, manifests, secrets, or PII samples. | README RAG boundary | Must |
| BB-09 | Session scoping is hybrid: cold catalog index, warm session graph (+ one-hop joins), on-demand deepen. | README | Must |
| BB-10 | Every read SQL and every mutation is audited; mutations store Iceberg before/after snapshot ids. | README security | Must |
| BB-11 | SQL executes as the user principal with catalog ACL. Exploratory reads are LIMITed. | README | Must |
| BB-12 | Eval suite **E1–E8** (`scenarios/enterprise-retail-e1-e8.md`) is the POC acceptance conversation contract. | ADR 0004 | Must |
| BB-15 | Retail mart: fiscal calendar, star joins, semi-additive inventory (never `SUM` snapshots across days); optional promo `draft`→`approved`. | E1, E5, E8 | Must |
| BB-20 | Visible working set of tables and assumptions in the UI. | README UX | Must |
| BB-21 | Glossary edits are owner workflows, not casual chat. | README | Must |
| BB-22 | Catalog comments and glossary text are treated as untrusted prompt input (injection sanitization). | README corner cases | Must |
| BB-23 | Schema drift invalidates session semantic pack on catalog version change. | README | Must |
| BB-24 | Ambiguous columns/joins: one sharp clarification or FK/user confirm — no hallucinated joins. | README | Should |
| BB-25 | SaaS interactive engines (Trino/StarRocks) and Delta/Hudi are documented extension seams, not POC runtime. | ADR 0001 | Could |
| BB-26 | E1: category margin for a fiscal period using glossary margin. | E1 | Must |
| BB-27 | E2: same-store YoY for a region on fiscal week alignment. | E2 | Must |
| BB-28 | E3: promo lift vs non-promo without double-counting lines. | E3 | Must |
| BB-29 | E4: top stores by return rate over an explicit window. | E4 | Must |
| BB-30 | E5: weeks of supply; never `SUM(on_hand_qty)` across days. | E5 | Must |
| BB-31 | E6: new vs returning customers by channel with stated definition. | E6 | Must |
| BB-32 | E7: brand revenue/units for markdown promos in a fiscal period. | E7 | Must |
| BB-33 | E8: confirm-gated keyed promo approve + undo via snapshot. | E8 | Must |

### Demoted (v1.0 archive — not POC acceptance)

| ID | Statement | Priority |
|----|-----------|----------|
| BB-13 | S1 subscriptions… | Could / archive |
| BB-14 | S2 leave/hike… | Could / archive |
| BB-16 | S4 cash runway… | Could / archive |
| BB-17 | S5 banking… | Could / archive |
| BB-18 | S6 travel energy… | Could / archive |
| BB-19 | S7 warehouse ops… | Could / archive |

---

## Whitebox (per component)

### Conversation / UI — `apps/chat/`, `services/control_api/`

| ID | Statement |
|----|-----------|
| WB-UI-01 | Chat UI does not connect to DuckDB, MinIO, or the LLM provider. |
| WB-UI-02 | Write confirm presents table, row count, NL diff, and SQL; confirm posts `confirm_token` only. |
| WB-UI-03 | Progress events map to stages: planning, semantics, explain, scan, narrate. |
| WB-UI-04 | Working-set panel reflects server session state. |
| WB-API-01 | Session and turn APIs are tenant-scoped (`tenant_id` on every row). |
| WB-API-02 | Turn responses stream assistant events (text, clarify, preview, error). |

### Agent — `services/agent/`

| ID | Statement |
|----|-----------|
| WB-AG-01 | Skill router uses owner tags + intent; fallback is generic analyst. |
| WB-AG-02 | Tools are the only way to touch catalog, SQL, or writes. |
| WB-AG-03 | `propose_sql` is validated against live schema before execute. |
| WB-AG-04 | Narration never invents rows not returned by the engine. |
| WB-AG-05 | *(Demoted)* Banking skill write ban — out of POC. |
| WB-AG-06 | *(Demoted)* S7 orchestrator ban — out of POC. |

### Semantic — `services/semantic/`

| ID | Statement |
|----|-----------|
| WB-SEM-01 | Index contents limited to README “Put in RAG” assets. |
| WB-SEM-02 | Metric formulas come from glossary rows, not model weights. |
| WB-SEM-03 | Warm pack includes in-play tables + one-hop join neighbors. |
| WB-SEM-04 | Deepen (stats/samples) only on ambiguity or SQL failure; samples are capped and non-PII. |
| WB-SEM-05 | Rebuild index from catalog + glossary after restore; vectors are derived. |

### Catalog / execution / policy — `services/catalog/`, `services/execution/`, `services/policy/`

| ID | Statement |
|----|-----------|
| WB-CAT-01 | Connector lists namespaces/tables and fetches schema, properties, snapshots, write-allow-list props. |
| WB-CAT-02 | Agent never invents file paths or scans raw Parquet outside the engine. |
| WB-EX-01 | Engine is DuckDB over Iceberg; EXPLAIN available for `explain_sql`. |
| WB-EX-02 | Reads: timeout + max rows. Writes: UPDATE/MERGE only. |
| WB-POL-01 | Allow-list, confirm token, keyed predicate, and statement type are enforced server-side (not in the LLM). |
| WB-POL-02 | S3 promo status transitions: `draft` → `approved` only. |
| WB-POL-03 | *(Demoted)* S7 blocking waiver rules — out of POC. |
| WB-POL-04 | Forbidden: DROP/DELETE TABLE, unbounded UPDATE; writes only on allow-listed promo columns in POC. |

### Control store — `services/control_store/`

| ID | Statement |
|----|-----------|
| WB-CTL-01 | Schema includes `tenant_id` on all tables; v1 value `personal`. |
| WB-CTL-02 | Audit records principal, SQL, timestamps, rowcount; mutations add snapshot ids and keys. |
| WB-CTL-03 | Confirm tokens are single-use, bound to session, preview hash, and expiry. |
| WB-CTL-04 | Postgres is backup/restore source for sessions/glossary/audit; not Iceberg data. |

### Warehouse / eval — `warehouse/`, `eval/`

| ID | Statement |
|----|-----------|
| WB-WH-01 | Seed tables match enterprise mart + E1–E8 contracts (synthetic identifiers only). |
| WB-WH-02 | Owner glossary seed includes: margin, net_sales, same_store, weeks_of_supply, fiscal_period, markdown. |
| WB-EV-01 | Harness scores E1–E8 on clarification quality, SQL validity, glossary use, ACL, write protocol, `tenant_id=demo`. |
| WB-EV-02 | Merge CI is mock LLM + deterministic tests; live Ollama/cloud eval is optional or nightly. |
| WB-EV-03 | Switching embedding model rebuilds the vector index. |

### LLM adapter — `services/agent/llm/`

| ID | Statement |
|----|-----------|
| WB-LLM-01 | Single adapter; POC runtime **requires** `LLM_PROVIDER=ollama`; no forked agent. |
| WB-LLM-02 | Policy executes in-process regardless of provider. |
| WB-LLM-03 | Startup health check for the configured provider. |
| WB-LLM-04 | Audit stores provider + model id on each turn. |

---

## UX mocks

None. Treat **E1–E8** turn tables in `scenarios/enterprise-retail-e1-e8.md` as the UX contract until mocks exist.

## Coverage notes for HLD traceability

Map each BB-* to Architecture and/or a Detailed Design component. Map each WB-* to the matching Component summary row. Recovery/restore must cite WB-SEM-05, WB-CTL-04, BB-18 (undo), BB-23 (invalidation).
