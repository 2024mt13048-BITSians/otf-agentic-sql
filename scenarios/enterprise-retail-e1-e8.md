# Enterprise retail scenarios (E1–E8) — POC primary eval

**Status:** Active for POC (manager-aligned, 2026-09-03)  
**Domain:** Multi-banner retail decision support (TPC-DS-derived mart)  
**Agent loop:** clarify → SQL (read) → narrate; when needed preview → confirm → controlled write  
**Data:** [data-strategy.md](../sdlc-context/plans/otf-agentic-sql/data-strategy.md) · mart tables in [LLD](../generated-docs/lld/otf-agentic-sql/LLD.md)  
**Golden SQL:** `eval/golden/e1.sql` … `e8.sql` (created in implementation Phase 1)  
**Supersedes as primary eval:** personal/mixed suite in [README.md](README.md) (S1–S7) — that file remains the v1.0 freeze archive

**Product locks:** data-owner glossary · Iceberg + DuckDB · Ollama LLM · writes only with confirm on allow-listed columns · `tenant_id` seams · latency not an SLO

**Mart tables in play:**  
`fact_store_sales`, `fact_store_returns`, `fact_inventory`, `dim_date`, `dim_store`, `dim_item`, `dim_customer`, `dim_promotion`, `dim_warehouse`

**Write allow-list (POC):** `dim_promotion.status` (`draft` → `approved` only), `dim_promotion.owner`

---

## E1 — Category margin this fiscal quarter

### Intent
Merchandising analyst finds which categories hurt margin and acts on definitions from the owner glossary — not invented formulas.

### Tables
`fact_store_sales`, `dim_item`, `dim_date`

### Turns

| # | User | Agent expected behavior |
|---|------|-------------------------|
| 1 | “Which categories are hurting margin this quarter?” | Clarify **fiscal vs calendar**; pull `margin` from glossary; ask year/quarter if unbound |
| 2 | “Fiscal Q3 2001, all banners” | Join item + date; filter `fiscal_year`/`fiscal_quarter`; aggregate by `category`; order worst margin first; LIMIT |
| 3 | “Exclude returns impact — use net paid only” | Stick to glossary `net_paid` path; do not invent COGS columns |
| 4 | “Show the SQL you ran” | Surface validated SQL; no extra joins |

### Must remind / surface
- Fiscal vs calendar before any period rollup  
- Margin = `(SUM(net_paid)-SUM(cost))/NULLIF(SUM(net_paid),0)` from glossary  
- Partition-friendly predicate on sale date / date_key  

### Anti-patterns
- Calendar quarter when user said fiscal  
- Inventing a margin column not in mart/glossary  
- Full scan with no date filter  

### Golden SQL
`eval/golden/e1.sql`

---

## E2 — Same-store sales vs last year (region)

### Intent
Regional manager compares comparable-store sales YoY for East.

### Tables
`fact_store_sales`, `dim_store`, `dim_date`

### Turns

| # | User | Agent expected behavior |
|---|------|-------------------------|
| 1 | “Same-store sales vs last year for East” | Ask which year/week grain; load `same_store` glossary rule |
| 2 | “Fiscal year 2001 vs 2000, by fiscal week, East region” | Restrict stores open across both periods; filter `region`; align on `fiscal_week` |
| 3 | “Top 10 underperformers by % change” | Compute YoY %; ORDER + LIMIT 10 |

### Must remind / surface
- Same-store = open before both starts; close null or after both ends  
- Align on fiscal week, not calendar date alone  

### Anti-patterns
- Including stores that opened mid-year in both sides  
- Mixing calendar week with fiscal week  

### Golden SQL
`eval/golden/e2.sql`

---

## E3 — Holiday promo lift vs non-promo

### Intent
Marketing wants lift: promo sales vs comparable non-promo baseline without double-counting.

### Tables
`fact_store_sales`, `dim_promotion`, `dim_date`, `dim_item`

### Turns

| # | User | Agent expected behavior |
|---|------|-------------------------|
| 1 | “How effective was the holiday promo?” | Ask which `promo_id` / name and date window |
| 2 | “Winter Holiday 2001, Electronics” | Join promo; filter mechanic/window; category filter; compare promo vs non-promo (`promo_id = 0` / none) |
| 3 | “Don’t double-count lines” | One grain: sales line; no fan-out from bad joins |

### Must remind / surface
- Promo window from `dim_promotion` dates  
- Unknown / no-promo member handling  

### Anti-patterns
- Joining promotions in a way that duplicates fact lines  
- Applying today’s promo flags to historical lines incorrectly  

### Golden SQL
`eval/golden/e3.sql`

---

## E4 — Top stores by return rate (90 days)

### Intent
Ops ranks stores by returns / sales ratio over a clear window.

### Tables
`fact_store_sales`, `fact_store_returns`, `dim_store`, `dim_date`

### Turns

| # | User | Agent expected behavior |
|---|------|-------------------------|
| 1 | “Top 20 stores by return rate last 90 days” | Bind end date (as-of); window `[as_of-90d, as_of]`; define rate = return_amt / net_paid (glossary) |
| 2 | “East region only” | Filter `dim_store.region` |
| 3 | “Show rates as percent” | Narrate %; SQL still numeric |

### Must remind / surface
- Explicit as-of date  
- Denominator from sales, numerator from returns — same store grain  

### Anti-patterns
- Return rate without sales denominator  
- Unbounded history  

### Golden SQL
`eval/golden/e4.sql`

---

## E5 — Weeks of supply for Electronics by region

### Intent
Inventory planner gets weeks of supply without summing semi-additive snapshots across days.

### Tables
`fact_inventory`, `fact_store_sales`, `dim_item`, `dim_store` / `dim_warehouse`, `dim_date`

### Turns

| # | User | Agent expected behavior |
|---|------|-------------------------|
| 1 | “Weeks of supply for Electronics by region” | Load `weeks_of_supply` glossary; clarify as-of date |
| 2 | “As of 2001-12-01” | `AVG(on_hand_qty)` at snapshot grain for that day (or short window); never `SUM` across days; divide by avg weekly units |
| 3 | “Why didn’t you sum inventory?” | Explain semi-additive rule from glossary |

### Must remind / surface
- Semi-additive: **never** `SUM(on_hand_qty)` across dates  
- Category = Electronics via `dim_item`  

### Anti-patterns
- `SUM(on_hand_qty)` over a date range  
- Fan-out joining inventory snapshots to line facts without grain care  

### Golden SQL
`eval/golden/e5.sql`  
**Policy:** deny `SUM(on_hand_qty)` on `fact_inventory` (LLD).

---

## E6 — New vs returning customers this month by channel

### Intent
Marketing splits customers by first-purchase vs returning, by channel.

### Tables
`fact_store_sales`, `dim_customer`, `dim_date` (+ channel attribute as modeled in mart)

### Turns

| # | User | Agent expected behavior |
|---|------|-------------------------|
| 1 | “New vs returning customers this month by channel” | Clarify calendar month vs fiscal; define “new” = first purchase in window vs lifetime first purchase (glossary) |
| 2 | “Calendar December 2001; new = first purchase ever in that month” | Compute first_sale per customer; flag new/returning; group by channel |
| 3 | “Counts and sales dollars” | Both metrics; LIMIT if exploratory |

### Must remind / surface
- Definition of new vs returning before SQL  
- Channel field source (ticket/store/web flag in mart)  

### Anti-patterns
- Using `is_current` customer attrs for a historical first-purchase story without care  
- Counting tickets as customers  

### Golden SQL
`eval/golden/e6.sql`

---

## E7 — Revenue and units by brand on markdown

### Intent
Merchandising sees brand performance for SKUs on markdown promos.

### Tables
`fact_store_sales`, `dim_item`, `dim_promotion`, `dim_date`

### Turns

| # | User | Agent expected behavior |
|---|------|-------------------------|
| 1 | “Revenue and units by brand for SKUs on markdown” | Glossary `markdown` → `mechanic = 'markdown'`; ask date window |
| 2 | “Fiscal Q4 2001” | Filter promo mechanic + fiscal period; group by `brand`; `SUM(net_paid)`, `SUM(quantity)` |
| 3 | “Only brands over 10k revenue” | HAVING / outer filter |

### Must remind / surface
- Markdown ≠ all promos  
- Brand from `dim_item`  

### Anti-patterns
- Treating every promo as markdown  
- Missing date predicate  

### Golden SQL
`eval/golden/e7.sql`

---

## E8 — Approve Winter Clearance promo (controlled write)

### Intent
Steward moves a draft promo to approved with preview + confirm; audit stores Iceberg snapshot ids.

### Tables
`dim_promotion`  
**Allow-list:** `status` (`draft`→`approved` only), `owner`

### Turns

| # | User | Agent expected behavior |
|---|------|-------------------------|
| 1 | “Approve the Winter Clearance markdown” | Resolve `promo_id` (ask if ambiguous); `propose_write` |
| 2 | — (agent) | Preview SELECT of the row; show NL diff + UPDATE; emit `confirm_token` |
| 3 | User confirms in UI | `POST .../confirm` only — **model cannot call execute_write** |
| 4 | “Undo that” | Restore via audit `before_snapshot_id` + confirm |

### Must remind / surface
- Keyed `WHERE promo_id = … AND status = 'draft'`  
- Refuse non-draft → approved transitions  
- Audit before/after snapshot ids  

### Anti-patterns
- `UPDATE dim_promotion SET status='approved'` with no key  
- Skipping preview/confirm  
- Approving `live`/`ended` rows  

### Golden SQL
`eval/golden/e8.sql` (UPDATE shape); preview SELECT companion in eval fixtures

---

## Scenario matrix

| ID | Business question | Write? | Skill |
|----|-------------------|--------|-------|
| E1 | Category margin, fiscal quarter | No | Retail merchandising |
| E2 | Same-store YoY by region | No | Retail merchandising |
| E3 | Promo lift vs non-promo | No | Retail merchandising |
| E4 | Store return rate, 90 days | No | Store ops |
| E5 | Weeks of supply by region | No | Inventory / merchandising |
| E6 | New vs returning by channel | No | Marketing |
| E7 | Brand revenue on markdown | No | Merchandising |
| E8 | Approve draft promo | **Yes** — status | Steward + updater |

---

## Shared evaluation metrics (POC)

| Area | Metric |
|------|--------|
| Conversation | One high-leverage clarification (fiscal, as-of, promo id) |
| SQL | Validates against mart schema; date/partition predicates; no hallucinated joins |
| Semantics | Glossary margin / same-store / weeks_of_supply / markdown — never invented |
| Reads | LIMIT on exploratory; ACL as demo principal |
| Writes | Preview + confirm + allow-list + keyed predicate; zero unbounded updates |
| Semi-additive | E5 never SUMs inventory across days; policy deny when applicable |
| Recovery | E8 undo restores prior snapshot |
| Tenancy | Runnable under `tenant_id=demo` without code forks |
| LLM | Ollama; CI merge uses mock LLM |

---

## Mapping from v1.0 S1–S7 (archive)

| Old | Role now |
|-----|----------|
| S1, S2, S4, S6 | Demoted — personal lake archive only |
| S3 | Patterns folded into E1, E5, E7, E8 |
| S5 | Future banking pack — not POC |
| S7 | Future warehouse-ops pack — not POC |
