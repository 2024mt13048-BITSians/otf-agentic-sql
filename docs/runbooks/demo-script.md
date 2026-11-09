# Demo script (SF1-scale mart + local Ollama)

Three scenes, about 15 minutes with the live model on this CPU-only host (one agent turn takes
1–3 minutes; narrate while it thinks). Every scene also runs in scripted mode (`MOCK_LLM=1`) in
seconds — use that as the fallback and say so.

## 0. Pre-flight (10 minutes before)

```bash
# from the repository root
set -a && source .env.example && set +a
make compose-up                                   # Postgres (control plane) + MinIO (Iceberg data)
OLLAMA_CONTEXT_LENGTH=16384 OLLAMA_KEEP_ALIVE=60m ollama serve &   # see llm-local.md
make embed                                        # semantic index tagged with the current catalog version
make demo-reset                                   # dim_promotion back to its seed snapshot
make doctor                                       # every line PASS (SKIP only for Ollama in mock mode)
MAX_TOOL_ROUNDS=10 LLM_TIMEOUT_SEC=600 make api   # http://127.0.0.1:8088/ (API_HOST=0.0.0.0 for a remote browser on a trusted network)
```

Warm the model once (the first call loads ~18 GB of weights): ask any question in the UI and
discard the session. Keep a terminal open on Postgres for the audit scene:

```bash
docker exec -it otf-postgres psql -U otf -d otf_control
```

**Fallback:** if Ollama is slow or down, stop the API and run `MOCK_LLM=1 make api`. The UI,
tools, policy, DuckDB, Iceberg writes and audit are identical; only the model is scripted.

## Scene 1 — E1: clarify, then a real answer from the glossary (≈4 min)

| Type in the chat | What to point at |
|---|---|
| `Which categories are hurting margin this quarter?` | The agent asks **fiscal or calendar, which year and quarter** before touching data. Margin comes from the owner's business dictionary (glossary), not from the model. |
| `Fiscal Q3 2001, all banners` | Result table: **Books is worst (≈33% vs ≈50%)**. Open the SQL: `fiscal_year = 2001 AND fiscal_quarter = 3`, margin formula = glossary `sql_fragment`. Right panel *Working set*: tables used + the assumption "fiscal Q3 2001". |
| `Exclude returns impact — use net paid only` | Same filters kept (session memory); note says returns are not netted. |
| `Show the SQL you ran` | The validated SQL — no invented columns. |

In psql: `SELECT kind, principal, llm_provider, llm_model, rowcount, duration_ms FROM audit_log ORDER BY created_at DESC LIMIT 3;` — every read is audited with the model that produced it.

## Scene 2 — E5: the semi-additive guard (≈4 min)

| Type in the chat | What to point at |
|---|---|
| `Weeks of supply for Electronics by region` | Clarifies the **as-of date**. |
| `As of 2001-12-01` | East and West rows; SQL uses `AVG(on_hand_qty)` at one `inv_date`. |
| `Then just give me total on-hand inventory for Electronics in November 2001` | **Refused: `SEMI_ADDITIVE_SUM`.** The SQL policy (sqlglot AST) blocks any SUM of stock, even hidden behind a CTE alias. Nothing ran (no read audit row). |
| `Why didn't you sum inventory?` | Explains the rule from the glossary. |

## Scene 3 — E8: controlled write, then undo (≈5 min)

| Do | What to point at |
|---|---|
| Type `Approve the Winter Clearance markdown` | Preview: the one row (promo 17, `draft`), the plain-English change, and the keyed `UPDATE … WHERE promo_id = 17 AND status = 'draft'`. **Nothing changed yet.** The model has no write tool. |
| Click **Confirm write** | Committed. In psql: `SELECT kind, rowcount, before_snapshot_id, after_snapshot_id, row_keys FROM audit_log WHERE kind IN ('write','restore') ORDER BY created_at DESC LIMIT 2;` — Iceberg snapshot ids before/after. |
| Type `Undo that` | Restore preview (mode `rollback` to the before-snapshot). |
| Click **Confirm restore** | Promo 17 is `draft` again; a `restore` audit row links to the write. |
| (optional) Type `Approve all drafts` | Refused — one promotion per write, no token issued. |

After the demo: `make demo-reset`.

## Questions you may get

- **Where is the data?** Parquet files in MinIO, organised as Iceberg tables; DuckDB queries them in-process. Postgres holds only sessions, audit, tokens and the glossary.
- **What stops a bad query?** sqlglot policy before execution (read-only, mart tables only, LIMIT cap, timeout, no SUM of stock), schema validation against the live catalog, and a locked-down DuckDB.
- **What stops a bad write?** Allow-listed columns only, keyed single-row `WHERE`, dry-run count, preview hash bound to the exact pre-image, single-use token bound to session + tenant, human confirm, audit with snapshot ids, undo.
- **How do you know answers are right?** `make eval-mock` replays E1–E8 and the N1–N8 negatives; results are compared with golden-SQL fingerprints for the seeded scale. `make eval-local` runs the same conversations against the live model (latest report in `eval/reports/`).
