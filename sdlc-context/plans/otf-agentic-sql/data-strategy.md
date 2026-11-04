# Data strategy — enterprise conversational SQL POC

**Feature slug:** `otf-agentic-sql`  
**Status:** Accepted for POC (manager-aligned 2026-09-03)  
**Feature slug:** `otf-agentic-sql`  
**Date:** 2026-09-03  
**Related:** [architecture.md](../../../architecture.md), [plan.md](plan.md), [ADR 0004](../../../decisions/0004-enterprise-data-poc.md), [enterprise-retail-e1-e8.md](../../../scenarios/enterprise-retail-e1-e8.md)

This document answers: *Should we source an open-source enterprise dataset, model it into a target schema, and use it as the backend for end-to-end NL → SQL → execution?* **Yes — that is the recommended path.** Details below.

---

## 1. Recommendation (short)

| Decision | Choice |
|----------|--------|
| **Primary domain** | **Retail / e-commerce decision support** (sales, stores, products, promotions, customers, inventory) |
| **Data source** | **TPC-DS** (open benchmark schema + synthetic generator) — not a tiny toy DB |
| **Modeling** | Curate **8–12 business-friendly tables** from TPC-DS; rename/document columns for business users; publish owner glossary |
| **Scale** | Start **SF1** (~1 GB, multi-million fact rows) → prove agent → scale **SF10** (~10 GB) for “millions across tables” demo |
| **Hosting** | On-prem style: Iceberg on MinIO + DuckDB (aligns with architecture) **or** Postgres loaded from the same Parquet — same SQL surface for the agent |
| **Scenarios** | **8** conversational business scenarios with **golden SQL** (read-heavy; 1–2 confirm-gated writes on allow-listed columns) |
| **What we keep from v1.0** | Agent loop, glossary ownership, policy gate, Iceberg audit — **retire personal-life scenarios (S1/S2/S4/S6) as the primary story**; keep them optional smoke tests if useful |

**Why TPC-DS over inventing our own millions of rows:** industry-standard retail warehouse shape, documented relationships, reproducible generators, scale knobs, no PII, no licensing fight for a POC.

---

## 2. What the feedback requires (acceptance checklist)

| Stakeholder ask | How this strategy meets it |
|-----------------|----------------------------|
| Broader, generic, enterprise-level use case | One coherent retail BI domain — not personal subscriptions / hiking |
| Clear business context | §3 one-pager: who the user is, what decisions they make |
| Precise tables, columns, descriptions | Curated schema + column dictionary + ER narrative (§4) |
| Easy for business users to query conversationally | Friendly table names, glossary synonyms, grain stated per table |
| Millions of records | TPC-DS SF1+ fact tables (store_sales alone is multi-million at SF1) |
| 5–10 scenarios + SQL from conversation | Eight scenarios with NL → expected SQL (§6) |
| Data acquisition strategy | Generate from open TPC-DS tools; no production customer data (§5) |
| On-prem style backend | Local MinIO/Postgres/DuckDB; no cloud warehouse required for POC |
| E2E: chat → SQL → execute → validate | Golden SQL + row-hash / result-shape checks against live DB |

---

## 3. Business context (enterprise)

**Company (synthetic):** Contoso-style **multi-banner retail** operating stores and an online channel across US regions.

**Primary users of the agent (personas):**

| Persona | Typical questions |
|---------|-------------------|
| Merchandising analyst | Category margin, promo effectiveness, markdown vs sell-through |
| Store ops / regional manager | Same-store sales, inventory weeks of supply, underperforming stores |
| Finance / FP&A | Revenue vs prior year, returns rate, channel mix |
| Marketing | Customer segments, promo redemption, new vs returning buyers |
| Data steward (light) | Approve a promo status change (controlled write) |

**Decisions the POC must support:** which categories / stores / promos to act on — answered by **correct grain, date windows, and joins**, not by inventing metrics.

**Non-goals for this data pack:** real customer PII, real bank books, running ETL pipelines (agent may *read* freshness metadata later; not required for first enterprise POC).

---

## 4. Target schema (curated from TPC-DS)

TPC-DS has 24 tables. For a conversational POC we **do not** expose all of them. We publish a **business mart** with clear names. Physical load can keep TPC-DS native names in a `raw_` schema and expose views / Iceberg tables with business names.

### 4.1 Tables (proposed mart)

| Business table | TPC-DS source (typical) | Grain | Role |
|----------------|-------------------------|-------|------|
| `fact_store_sales` | `store_sales` | one sold line (ticket × item) | Primary revenue / units fact |
| `fact_store_returns` | `store_returns` | one return line | Returns / net sales |
| `fact_inventory` | `inventory` | item × warehouse × date (snapshot) | Semi-additive stock |
| `dim_date` | `date_dim` | one calendar day | Fiscal/calendar filters |
| `dim_store` | `store` | one store | Geography, banner |
| `dim_item` | `item` | one SKU (current attrs) | Category, brand, class |
| `dim_customer` | `customer` (+ demographics as needed) | one customer | Segment, loyalty |
| `dim_promotion` | `promotion` | one promo | Mechanic, window, status |
| `dim_channel` | derived / `s_ticket` channel flags | store vs web (simplify) | Channel mix |

Optional later: `fact_web_sales`, `dim_warehouse` — add only if a scenario needs them.

### 4.2 Relationships (business narrative)

```text
fact_store_sales
  → dim_date       (sale_date)
  → dim_store      (store)
  → dim_item       (item / SKU)
  → dim_customer   (customer; unknown member allowed)
  → dim_promotion  (promo; may be “no promo”)

fact_store_returns
  → same dimensions; links to original sale when present

fact_inventory
  → dim_date, dim_item, dim_warehouse (or store-mapped warehouse)
  **Must not be SUMmed across dates** (semi-additive)
```

### 4.3 Column discipline (required before load)

For every column in the mart, document: **name, type, business meaning, example values, nullability, join role**. Publish as `warehouse/docs/column-dictionary.md` (LLD/data pack deliverable). Agent glossary consumes the same text.

**Example (illustrative — finalize in data pack):**

| Column | Table | Meaning |
|--------|-------|---------|
| `net_paid` | `fact_store_sales` | Amount customer paid for the line after discount, before tax |
| `quantity` | `fact_store_sales` | Units sold on the line |
| `ss_sold_date_sk` / `sale_date` | fact ↔ dim_date | Sale calendar day (partition key) |
| `i_category` | `dim_item` | Merchandising category (e.g. Books, Electronics) |
| `p_channel_email` … | `dim_promotion` | Promo channel flags — map to a single `promo_mechanic` in glossary where helpful |

### 4.4 Owner glossary (must ship with schema)

| Term | Definition the agent must use |
|------|-------------------------------|
| Gross sales | Sum of extended list/sales amount before returns |
| Net sales | Gross − returns (state exact columns) |
| Margin | (net sales − cost) / net sales — **cost column named explicitly** |
| Same-store | Stores open in both comparison periods |
| Weeks of supply | Inventory / average weekly sales — **average** inventory snapshots, never SUM across days |
| Fiscal period | Map from `dim_date` fiscal fields; default clarify fiscal vs calendar |

---

## 5. Data acquisition strategy

### 5.1 Preferred: generate TPC-DS (open)

| Step | Action |
|------|--------|
| 1 | Use an open generator (e.g. DuckDB `tpcds`, Spark TPC-DS kit, or dsdgen) — **no customer data** |
| 2 | Generate **SF1** first (~1 GB): enough for multi-million fact rows and CI |
| 3 | Load into Iceberg (MinIO) **and/or** Postgres for “on-prem relational” demos |
| 4 | Create business-named views/tables + column comments |
| 5 | Scale to **SF10** when agent SQL is stable (disk/RAM permitting) |

**Licensing:** TPC benchmark tools have TPC license terms — fine for internal POC/benchmarking; do not claim TPC certification. Document attribution in `warehouse/README.md`.

### 5.2 Alternatives (if TPC-DS tooling is blocked)

| Option | Pros | Cons |
|--------|------|------|
| **DuckDB / Spark built-in TPCDS** | Fast path on laptop | Still need friendly renaming |
| **Synthetic retail generators** (custom Faker/Polars) | Full control of column names | Reinvents relationships; weaker credibility |
| **Banking simulators** (open GitHub / FinForge-class) | Enterprise finance story | Different domain; rewrite scenarios |
| **Public CSVs** (Kaggle retail) | Easy download | Often messy schemas, weak FK story, PII risk |
| **AdventureWorks / Northwind** | Familiar | **Too small** — fails “millions of rows” bar |

**Do not** use production Cohesity / customer lake data for this POC.

### 5.3 Hosting (on-prem style)

Align with existing architecture:

```text
Generator → Parquet / Iceberg tables on MinIO
         → DuckDB executes SQL (agent execution plane)
Optional: COPY same mart into Postgres for “classic RDBMS” demo path
```

Both backends validate the **same** golden SQL (dialect differences called out in LLD: date functions, etc.). Prefer **one primary** for the agent (DuckDB+Iceberg) to avoid dual dialect debt; use Postgres as optional mirror.

### 5.4 Volume targets

| Scale | Approx size | Fact rows (order of magnitude) | Use |
|-------|-------------|-------------------------------|-----|
| SF1 | ~1 GB | store_sales ~2.6M+ | Dev, CI, first demos |
| SF10 | ~10 GB | tens of millions | Stakeholder “enterprise scale” demo |
| SF100 | ~100 GB | — | Out of scope unless infra exists |

---

## 6. Eight business scenarios (NL → SQL)

Each scenario: **user intent**, **tables**, **expected SQL shape**, **agent clarifications**, **anti-patterns**. Full golden SQL files live later under `eval/golden/` after schema freeze.

| ID | Business question (conversation) | Primary tables | SQL pattern |
|----|----------------------------------|----------------|-------------|
| E1 | “Which categories hurt margin this fiscal quarter?” | sales, item, date | Aggregate by category; fiscal filter; cost vs net; clarify fiscal vs calendar |
| E2 | “Same-store sales vs last year for East region” | sales, store, date | Comparable-store set; YoY aligned on week; region filter |
| E3 | “How effective was the holiday promo — lift vs non-promo?” | sales, promotion, date, item | Promo vs control; window join; avoid double-counting |
| E4 | “Top 20 stores by return rate last 90 days” | sales, returns, store, date | Returns / sales ratio; date window; LIMIT |
| E5 | “Weeks of supply for Electronics by region” | inventory, sales, item, store | Semi-additive: avg inventory; never SUM qty across days |
| E6 | “New vs returning customers this month by channel” | sales, customer, date | First-purchase logic or tenure flag; channel mix |
| E7 | “Revenue and units by brand for SKUs on markdown” | sales, item, promotion, date | Filter promo/markdown; brand rollup |
| E8 | “Approve Winter Clearance promo to live” (write) | dim_promotion | Preview row → confirm → keyed UPDATE status; allow-list only |

**Optional E9/E10:** inventory stockouts risk; customer segment contribution to margin — add after E1–E8 pass.

These replace **personal** S1/S2/S4/S6 as the **primary eval suite**. Prior enterprise S3/S5/S7 ideas map roughly to E1/E5 (retail) and can inform glossary; banking S5 becomes a **future domain pack**, not the first POC.

---

## 7. How this plugs into the agent POC

```text
Business user chat
  → Agent (clarify + glossary)
  → propose_sql (validated against mart schema)
  → execute_read on DuckDB/Iceberg (or Postgres)
  → narrate results
  → (E8) propose_write → confirm → execute_write + snapshot audit
```

**Validation:** for each scenario, store golden SQL + expected result fingerprint (row count + checksum of sorted key columns). Agent-generated SQL must match fingerprint within tolerance (or EXPLAIN-equivalent plan checks for large SF10).

**Automation:** schema + load + golden SQL tests need **no LLM**. Conversation eval uses mock then live model (existing llm-and-automation.md).

---

## 8. Implementation approach (ordered)

| Phase | Deliverable | Exit criteria |
|-------|-------------|---------------|
| **D0** | Stakeholder accept this domain + TPC-DS | Written OK on retail + open generator |
| **D1** | Freeze mart DDL + column dictionary + ER | Business user can explain joins without engineer |
| **D2** | Generate SF1, load Iceberg/Postgres, row counts | Millions on fact tables; docs show counts |
| **D3** | Glossary + sample distincts (capped) | Agent search hits margin / same-store definitions |
| **D4** | Eight scenarios + golden SQL | Manual SQL runs succeed on live DB |
| **D5** | Wire agent eval to golden set | E2E NL→SQL→execute for ≥5 scenarios |
| **D6** | Optional SF10 + perf notes | Demo narrative “tens of millions of rows” |

Insert these as **Phase 1 replacement** in [plan.md](plan.md) (warehouse seed = TPC-DS mart, not personal tables). HLD should cite this file under Related documents / Requirements.

---

## 9. Risks and mitigations

| Risk | Mitigation |
|------|------------|
| TPC-DS names are cryptic (`ss_sold_date_sk`) | Business views + comments; never expose raw names in chat UX |
| Agent hallucinates joins | FK metadata + glossary join hints; clarify when ambiguous |
| Semi-additive inventory mistakes | Scenario E5 + glossary + eval anti-pattern tests |
| Dialect drift DuckDB vs Postgres | One primary engine for agent; mirror optional |
| SF10 too heavy for laptop | Cap demo queries with partition predicates; progress UX; scale only when needed |
| Scope creep (banking + retail + ops) | **One domain first**; banking as pack 2 |

---

## 10. Stakeholder decisions (closed 2026-09-03)

1. **Accept retail + TPC-DS** — **Accepted** (manager POC).  
2. **Primary engine:** DuckDB+Iceberg — **Accepted** (ADR 0003).  
3. **First demo scale:** SF1 (CI: `TPC_DS_TINY`) — **Accepted**.  
4. **Personal-life scenarios demoted** — **Accepted**; E1–E8 primary.

Next: Phase 0 implementation (repo skeleton).
