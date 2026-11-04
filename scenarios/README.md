# Eval / conversation scenarios

> **POC primary eval (manager-aligned, 2026-09-03):** use  
> **[`enterprise-retail-e1-e8.md`](enterprise-retail-e1-e8.md)** (E1–E8 on the TPC-DS retail mart).  
> This file (S1–S7) is the **v1.0 freeze archive** — demoted for the active POC. Do not treat S1–S7 as the implementation acceptance suite.

Golden paths for the agent loop: **clarify → SQL (read) → narrate**; when needed **preview → confirm → controlled write**.

**Product context (archive):** personal lake assistant first · data-owner glossary · latency OK · writes only with explicit confirm on allow-listed columns.

**Mix (archive):** S1, S2, S4, S6 are personal-lake scenarios. **S3, S5, S7 are enterprise analytics scenarios** (retail merchandising, retail banking, warehouse operations) that exercise dimensional modelling, semi-additive measures, point-in-time SCD2 joins, and data-quality/SLA metadata — the same agent loop under multi-tenant-shaped workloads.

---

## S1 — Subscriptions nearing expiry (+ opt-out write)

### Tables (illustrative)

```text
subscriptions(
  user_id, platform, plan_name, status, start_date, expiry_date,
  auto_renew boolean, mrr_amount, currency,
  interest enum('interested','neutral','not_interested'),
  content_quality_note varchar
)
```

**Write allow-list (owner):** `interest`, `content_quality_note`, `auto_renew` (optional)

### Turns

| # | User | Agent expected behavior |
|---|------|-------------------------|
| 1 | “Show subscriptions that are expiring” | Ask window; confirm timezone from glossary |
| 2 | “About 2–3 weeks” | Bind `[today, today+21d]`; filtered SELECT |
| 3 | “Only ones that won’t auto-renew” | Add `auto_renew = false` |
| 4 | “I’m done with StreamFlix — content isn’t good” | Preview rows; propose `interest='not_interested'` + note; **confirm** then UPDATE |

### Must remind / surface

- `expiry_date` + timezone  
- `auto_renew` urgency  
- `interest` before suggesting cancel/opt-out  

### Anti-patterns

- UPDATE without preview/confirm  
- Unbounded `UPDATE subscriptions SET …` without platform/key predicate  

---

## S2 — Work calendar vs hiking event (planner + priority write)

### Tables (illustrative)

```text
work_meetings(
  user_id, meeting_id, title, start_ts, end_ts,
  priority enum('P0','P1','P2','P3'),
  participation enum('active','passive','optional'),
  can_delegate boolean
)

hiking_events(
  event_id, name, start_date, end_date,
  location, distance_from_home_km, suggested_recovery_days
)

leave_balance(
  user_id, remaining_days, pending_requests
)
```

**Write allow-list (owner):** `work_meetings.priority`, `work_meetings.can_delegate`

### Turns

| # | User | Agent expected behavior |
|---|------|-------------------------|
| 1 | “Can I take 1–2 days leave for a trek?” | Planner skill; ask event + max leave days |
| 2 | “The April ridge trek” | Overlaps + weight priority / participation / distance / recovery |
| 3 | “What if I skip passive meetings?” | Re-rank options |
| 4 | “Drop the Friday sync to P3 — I’ll skip it” | Preview that `meeting_id`; confirm; UPDATE priority |

### Output shape

Ranked options (not a blunt yes/no), then optional confirmed mutation.

---

## S3 — Retail merchandising: margin & markdown effectiveness (star schema + SCD2)

*Enterprise scenario. Beautiful because it forces the agent to respect warehouse modelling rules — fiscal calendars, point-in-time dimensions, and semi-additive inventory — instead of naively summing columns.*

### Tables (retail sales mart, Iceberg)

```text
fact_sales_line(                       -- grain: one order line, one row
  sales_line_sk, order_id, order_line_no,          -- degenerate dimensions
  date_sk, store_sk, product_sk, promo_sk, customer_sk,
  qty, gross_amount, discount_amount, net_amount, cogs_amount,
  currency_code, order_ts, is_return boolean, source_updated_at
)
-- PARTITIONED BY days(order_ts), bucket(16, store_sk)

dim_product_scd2(                      -- type-2: history preserved
  product_sk, product_id, name, brand, category, subcategory,
  cost_price, list_price, private_label boolean,
  effective_from, effective_to, is_current boolean
)

dim_store(
  store_sk, store_id, banner, region, country, store_format,
  open_date, close_date, is_current boolean
)

dim_date(
  date_sk, cal_date, iso_week, fiscal_week, fiscal_period, fiscal_year, is_holiday
)

fact_inventory_snapshot(               -- grain: store × product × day (semi-additive)
  date_sk, store_sk, product_sk, on_hand_qty, on_order_qty, weeks_of_supply
)

dim_promotion(
  promo_sk, promo_id, promo_name,
  mechanic enum('markdown','bogo','coupon','none'), discount_pct,
  start_date, end_date, status enum('draft','approved','live','ended'), owner
)
```

**Write allow-list (owner):** `dim_promotion.status` (`draft` → `approved` only), `dim_promotion.owner`

### Turns

| # | User | Agent expected behavior |
|---|------|-------------------------|
| 1 | “Which categories are hurting margin this quarter?” | Clarify fiscal vs calendar quarter, banner scope, returns in/out; pull `gross_margin_pct` definition from owner glossary |
| 2 | “Fiscal Q3, EU banners, exclude returns” | Join `dim_date.fiscal_period` + `dim_store.region`; filter `is_return = false`; partition-friendly predicate on `order_ts` |
| 3 | “Split by promo mechanic, and show weeks of supply” | Join `dim_promotion`; **average** `weeks_of_supply` at the snapshot grain — never `SUM` a semi-additive measure |
| 4 | “Same-store only, versus last year” | Restrict to stores open across both periods (comparable-store rule from glossary); align on `fiscal_week`, not calendar date |
| 5 | “Approve the Winter Clearance markdown” | Preview the matching `dim_promotion` row; confirm; `UPDATE … WHERE promo_id = …` from `draft` to `approved`; audit snapshot ids |

### Must remind / surface

- Point-in-time joins: use `effective_from` / `effective_to` for historical periods, `is_current` only for “as of today” questions  
- Unknown member (`-1` surrogate key) when a fact arrives before its dimension row  
- Fiscal vs calendar period mismatch before any period comparison  
- Currency: `currency_code` per line, so reporting currency must be stated  

### Anti-patterns

- `SUM(on_hand_qty)` across dates (inventory is a snapshot, not a flow)  
- Restating history with current product attributes (`is_current = true` on a last-year question)  
- Fan-out double counting when joining line-grain facts to snapshot-grain inventory  
- Full-table scan with no `order_ts` filter

---

## S4 — Cash runway: accounts × bills × income

*Beautiful because money anxiety becomes a clear runway number and one actionable lever.*

### Tables

```text
accounts(
  account_id, name, balance, currency, as_of_date, liquidity enum('available','locked')
)

upcoming_bills(
  bill_id, payee, amount, due_date, category, is_discretionary boolean, status
)

income_schedule(
  income_id, source, amount, expected_date, certainty enum('confirmed','expected','uncertain')
)
```

### Turns

| # | User | Agent expected behavior |
|---|------|-------------------------|
| 1 | “Can I afford the next month without stress?” | Ask as-of date / which accounts count as available |
| 2 | — | Compute runway: available balances + confirmed income − mandatory bills |
| 3 | “What if I skip discretionary spend?” | Recompute excluding `is_discretionary` |
| 4 | “Which three bills should I watch first?” | Rank by due_date × amount within low-runway window |

### Must remind / surface

- `liquidity` (don’t treat locked savings as rent money)  
- Income `certainty`  
- Owner metric: definition of “runway days” in glossary  

### Anti-patterns

- Summing all accounts without liquidity filter  
- Treating uncertain income as cash in hand  

---

## S5 — Retail banking: portfolio balances, delinquency roll rates, restatement

*Enterprise scenario. Beautiful because “how is the book doing?” only has a defensible answer once grain, as-of FX, IFRS 9 staging, and late-arriving restatements are pinned down.*

### Tables (banking mart, Iceberg)

```text
fact_account_daily_snapshot(           -- grain: account × day (semi-additive)
  date_sk, account_sk, customer_sk, product_sk, branch_sk,
  eod_balance, avg_daily_balance_mtd, accrued_interest, interest_rate_bps,
  currency_code, is_dormant boolean
)

fact_loan_payment(                     -- grain: one payment event
  payment_id, date_sk, loan_account_sk, scheduled_amount, paid_amount,
  principal_amount, interest_amount, days_past_due_at_payment, channel
)

fact_delinquency_monthly(              -- grain: loan account × month end
  month_end_date, loan_account_sk,
  dpd_bucket enum('current','1-29','30-59','60-89','90+'),
  outstanding_principal, provision_amount, ifrs9_stage enum('1','2','3')
)

dim_customer_scd2(
  customer_sk, customer_id, segment enum('mass','affluent','private','sme'),
  risk_rating, kyc_status, onboarding_date, country,
  effective_from, effective_to, is_current boolean
)

dim_product_banking(
  product_sk, product_code,
  family enum('deposit','card','mortgage','personal_loan'),
  tenor_months, is_variable_rate boolean
)

fx_rate_daily(rate_date, from_currency, to_currency, rate)
```

Reads only in v1 — this book is regulatory reporting input, so no agent writes.

### Turns

| # | User | Agent expected behavior |
|---|------|-------------------------|
| 1 | “How is the mortgage book doing this year?” | Clarify grain (month-end vs daily), reporting currency, and whether “book” means originations or outstanding; read NII / outstanding definitions from owner glossary |
| 2 | “Month-end, EUR, outstanding principal” | Aggregate `fact_delinquency_monthly`; convert with `fx_rate_daily` **as of each month end**, not today’s rate |
| 3 | “Show the 30-59 → 90+ roll rate over six months” | Self-join consecutive month ends on `loan_account_sk`; state the denominator (prior-month bucket population) before showing numbers |
| 4 | “Break it out by segment at onboarding” | Point-in-time SCD2 join (`effective_from`/`effective_to` around `onboarding_date`), not `is_current` |
| 5 | “This number changed since Friday — why?” | Iceberg time travel: diff the two snapshot ids, attribute the delta to late-arriving payments / restated partitions, and name the pipeline run |

### Must remind / surface

- Balances are semi-additive: month-end or `avg_daily_balance_mtd`, never `SUM` across days  
- FX rate must match the reporting date of each row  
- IFRS 9 stage is not the same thing as a DPD bucket — use the owner glossary mapping  
- Dormant accounts and closed accounts belong in or out of the population explicitly  
- PII: account numbers and customer names stay masked unless ACL allows them  

### Anti-patterns

- `SUM(eod_balance)` over a date range  
- Single latest FX rate applied to a historical series  
- Current-row segment attribution for a historical cohort  
- Unbounded scans with no month/date partition predicate  

---

## S6 — Travel energy mode: meter × thermostat × trips

*Beautiful because the home becomes part of the trip plan — and supports a safe write.*

### Tables

```text
energy_daily(
  day, kwh, peak_kwh, cost_estimate
)

thermostat_schedule(
  segment_id, day_of_week, start_time, end_time,
  target_c, mode enum('home','away','sleep')
)

trips(
  trip_id, destination, depart_ts, return_ts, status
)
```

**Write allow-list (owner):** `thermostat_schedule.mode`, `thermostat_schedule.target_c` (for dated override rows if modeled)

### Turns

| # | User | Agent expected behavior |
|---|------|-------------------------|
| 1 | “I’m away next Thu–Mon — what will energy look like?” | Join trip window to historical away-day kWh if tagged; else ask |
| 2 | “Compare to last similar trip” | Time-bounded compare; explain assumptions |
| 3 | “Put the house in away mode for those days” | Preview schedule rows affected; confirm; controlled UPDATE/MERGE |
| 4 | “Undo that” | Prefer Iceberg snapshot rollback or inverse UPDATE with confirm |

### Must remind / surface

- Comfort vs savings tradeoff (owner glossary: min away temp)  
- Never change schedule outside the trip window  

---

## S7 — Warehouse operations: pipeline SLA, data quality, lineage (+ gated write)

*Enterprise scenario. Beautiful because the agent answers the question every analyst actually asks first — “can I trust this table right now?” — and the only write it makes is an auditable, expiring waiver.*

### Tables (data platform control mart)

```text
pipeline_run(
  run_id, pipeline_name, target_table, run_started_at, run_ended_at,
  status enum('success','failed','running'),
  rows_inserted, rows_updated, iceberg_snapshot_id,
  bytes_scanned, engine, cost_estimate_usd, backfill_requested boolean
)

table_freshness_sla(
  target_table, domain, owner, max_lag_minutes,
  criticality enum('P0','P1','P2'), schedule_cron
)

dq_check_result(
  check_id, run_id, target_table, check_name,
  check_type enum('not_null','unique','row_count_delta','referential','custom_sql'),
  severity enum('blocking','warn'), passed boolean,
  observed_value, threshold, measured_at
)

dq_exception(
  exception_id, target_table, check_name,
  status enum('open','acknowledged','waived','resolved'),
  waiver_expires_on, owner_note
)

table_lineage_edge(
  upstream_table, downstream_table, transform_type, last_verified_at
)
```

**Write allow-list (owner):** `dq_exception.status`, `dq_exception.waiver_expires_on`, `dq_exception.owner_note`, `pipeline_run.backfill_requested`

### Turns

| # | User | Agent expected behavior |
|---|------|-------------------------|
| 1 | “Is the sales mart safe to report on this morning?” | Latest **committed** successful run vs `max_lag_minutes`; list failing blocking checks; answer yes/no with the evidence |
| 2 | “It’s 40 minutes late — what’s upstream?” | Walk `table_lineage_edge` one or two hops up; name the failed or late parent run, not the downstream symptom |
| 3 | “Which P0 tables missed SLA this week, and what did the reruns cost?” | Join SLA to runs; breach count by criticality; sum `cost_estimate_usd`; group and LIMIT |
| 4 | “Waive the row_count_delta warning on `dim_promotion` until Friday — known backfill” | Preview the exception row; confirm; keyed `UPDATE` to `waived` with `waiver_expires_on`; refuse if `severity = 'blocking'` unless the caller is the table owner |
| 5 | “Kick off a backfill for yesterday’s partition” | Agent does not run pipelines: set `backfill_requested = true` on the keyed run row and say the orchestrator picks it up |

### Must remind / surface

- A waiver always has an expiry — no open-ended silencing of a check  
- Downstream consumers from lineage before declaring a table “safe”  
- `iceberg_snapshot_id` so the answer is reproducible later  
- A run that succeeded with zero rows is a suspect, not a pass  

### Anti-patterns

- Waiving a `blocking` check without owner identity  
- `UPDATE dq_exception SET status = 'waived'` with no `exception_id` predicate  
- Reading freshness from a `running` (uncommitted) run  
- Reporting SLA breaches without criticality, so P2 noise buries P0  

---

## Shared evaluation metrics

| Area | Metric |
|------|--------|
| Conversation | Asked the high-leverage clarification (not five weak ones) |
| SQL | Validates against schema; correct date windows; no hallucinated joins |
| Semantics | Uses **data-owner** glossary terms; doesn’t invent metrics |
| Reads | Never returns rows outside ACL; LIMIT on exploratory queries |
| Writes | Preview shown; confirm required; allow-list enforced; keyed predicate |
| UX | Progress visible when slow; optional note about faster SaaS engines |
| Tenancy-ready | Scenarios runnable under `tenant_id=personal` without code forks |

---

## Scenario matrix (quick map)

| ID | Domain | Tables joined | Write? | Skill flavor |
|----|--------|---------------|--------|--------------|
| S1 | Subscriptions (personal) | 1 | Yes — interest / notes | Lookup + updater |
| S2 | Leave / hike (personal) | 3 | Yes — meeting priority | Planner + updater |
| S3 | Retail merchandising (enterprise) | 6 | Yes — promo status | Warehouse analyst (star schema, SCD2) |
| S4 | Cash runway (personal) | 3 | No (v1) | Financial analyst |
| S5 | Retail banking portfolio (enterprise) | 6 | No — regulatory input | Risk / finance analyst (semi-additive, FX, IFRS 9) |
| S6 | Travel energy (personal) | 3 | Yes — thermostat away | Ops planner + updater |
| S7 | Warehouse operations (enterprise) | 5 | Yes — DQ waiver, backfill flag | Data engineering / platform ops |
