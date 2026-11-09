# Query the seeded mart without the agent

**Prereqs:** Compose up (`make compose-up`), mart seeded (`make seed`), control migrated (`make migrate && make seed-control`), venv deps installed.

```bash
# from the repository root
set -a && source .env.example && set +a
```

## 1. List golden scenarios

```bash
.venv/bin/python scripts/query_mart.py --list-scenarios
```

## 2. Run a planned scenario (E1–E7 reads + E8 preview)

```bash
.venv/bin/python scripts/query_mart.py --scenario e1
.venv/bin/python scripts/query_mart.py --scenario e2
.venv/bin/python scripts/query_mart.py --scenario e3
.venv/bin/python scripts/query_mart.py --scenario e4
.venv/bin/python scripts/query_mart.py --scenario e5
.venv/bin/python scripts/query_mart.py --scenario e6
.venv/bin/python scripts/query_mart.py --scenario e7
.venv/bin/python scripts/query_mart.py --scenario e8_preview
```

CSV:

```bash
.venv/bin/python scripts/query_mart.py --scenario e1 --csv
```

Scenario scripts live in `eval/golden/` and match [the E1–E8 scenarios](../scenarios/e1-e8.md).

## 3. Ad-hoc SELECT

```bash
.venv/bin/python scripts/query_mart.py --sql "SELECT promo_id, promo_name, status, mechanic FROM mart.dim_promotion"
.venv/bin/python scripts/query_mart.py --sql "SELECT category, COUNT(*) FROM mart.dim_item GROUP BY 1"
.venv/bin/python scripts/query_mart.py --file eval/golden/e1.sql
```

Policy applies automatically: DDL denied, `SUM(on_hand_qty)` denied, `LIMIT` injected on SELECT.

## 4. What each scenario checks

| ID | Question | Expect |
|----|----------|--------|
| E1 | Category margin fiscal Q3 2001 | Worst margin first — `Books` on both TINY and SF1-scale (SF1: ≈0.33 vs ≈0.50 for the rest) |
| E2 | Same-store East YoY by fiscal week | 20 of 25 East stores; the 5 that opened 2001-06-01 (stores 10–50) are excluded |
| E3 | Holiday promo vs non-promo Electronics | Both `promo` and `non_promo` buckets |
| E4 | East return rate last 90d as-of 2001-12-31 | Stores ranked by rate |
| E5 | Weeks of supply Electronics by region | `East` and `West`; as-of 2001-12-01; AVG, never SUM inventory |
| E6 | New vs returning Dec 2001 by channel | `new` / `returning` cohorts for both `store` and `web` |
| E7 | Brand revenue on markdown FY Q4 2001 | Brands with revenue > 10k |
| E8 preview | Draft Winter Clearance | `promo_id=17`, `status=draft` |

The SF1-scale generator (`warehouse/sf1_scale_mart.py`) hashes store, item, warehouse and late-customer keys so they do not move in lock-step with the row index, and adds deliberate structure the scenarios need: Books carry a 1.35× cost, stores 10/20/30/40/50 open 2001-06-01, customers 100001–102000 first buy in December 2001, and about 10% of lines have no promotion (`promo_id = 0`).

## 5. Controlled write (E8) — use tests or the chat UI, not the query CLI

```bash
.venv/bin/python -m pytest -q eval/test_conversations.py::test_e8_approve_confirm_undo_restores_preimage
make demo-reset            # put dim_promotion back to its seed snapshot afterwards (or before a demo)
```

That approves promo 17 through the API (preview → confirm), undoes it (restore preview → confirm), and checks the pre-image.

## 6. Full automated gates

```bash
.venv/bin/python -m pytest -q tests/test_policy_exec.py eval/test_golden.py tests/test_catalog.py
```

Golden results are checked against stored per-scale fingerprints in `eval/golden/expected/{tiny,sf1}.json`; the scale comes from `warehouse/.seed_state/scale.txt`. When you change a golden `.sql` file or a generator on purpose, regenerate and verify:

```bash
make golden-fingerprints   # rebuild expected/{tiny,sf1}.json from the generators in memory (no reseed)
make golden-check          # compare the live mart with the expected file for its seeded scale
```

## 7. If mart is empty / need SF1 scale

```bash
make compose-up
make seed              # TINY (~800 rows) — fast CI
make seed-sf1          # SF1-scale (~5.3M rows) — demo volume
make migrate
make seed-control
```

`make seed-sf1` first tries TPC-DS `dsdgen` through the DuckDB `tpcds` extension (from
`.duckdb_extensions/` or the extension repository). If the extension is unavailable it builds the
**SF1-scale synthetic mart** with TPC-DS SF1 order-of-magnitude volumes (`fact_store_sales` ≈ 2.88M);
all published results use this synthetic mart.