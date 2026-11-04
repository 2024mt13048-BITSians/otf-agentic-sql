# Agentic AI on Open Table Format (OTF) Metadata

**Status:** 🔒 **v1.0 — FROZEN** (design baseline, 2026-08-19). Further changes land in a v1.1 / POC pack, not by silently rewriting this baseline.  
**Created:** 2026-08-19  
**Updated:** 2026-11-04 (pointer only — POC closed: [`plan.md`](sdlc-context/plans/otf-agentic-sql/plan.md), demo in [`docs/runbooks/demo-script.md`](docs/runbooks/demo-script.md))  
**Working name:** Personal Lake Assistant (extensible to multi-tenant SaaS)

**POC direction (manager-aligned, 2026-09-03):** enterprise retail mart + **E1–E8** — see [`scenarios/enterprise-retail-e1-e8.md`](scenarios/enterprise-retail-e1-e8.md), [`decisions/0004-enterprise-data-poc.md`](decisions/0004-enterprise-data-poc.md), HLD/LLD under `generated-docs/`. The S1–S7 scripts below remain the frozen archive.

Frozen contents: this README · `[scenarios/README.md](scenarios/README.md)` (S1–S7 archive) · `[decisions/0001-product-direction.md](decisions/0001-product-direction.md)` · `[decisions/0002-freeze-v1.md](decisions/0002-freeze-v1.md)` · `[slides/](slides/index.html)` (7-slide outline deck). See `[CHANGELOG.md](CHANGELOG.md)`.

## One-line thesis

Use OTF metadata (Iceberg / Delta / Hudi) as a **permission-aware semantic grounding layer**, then let an agent **clarify intent → generate SQL → execute (read or controlled write) → explain results**, adapting behavior to the domain of the tables in the session.

---



## Locked product decisions (v1)


| Decision   | Choice                                                            | Implication                                                                                                |
| ---------- | ----------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------- |
| Tenancy    | **Personal lake first**, architecture ready for multi-tenant SaaS | Single-user catalog + control DB now; tenant_id, RLS, per-tenant RAG indexes later                         |
| Mutability | **Read-heavy + controlled writes**                                | SELECT by default; UPDATE/MERGE only after explicit user confirm on allow-listed columns                   |
| Latency    | **Not a hard constraint** for personal v1                         | Prefer simple engines (DuckDB / Spark SQL); UX shows progress + note that SaaS can swap to Trino/StarRocks |
| Glossary   | **Data owner** owns business glossary                             | Agent never invents metric definitions; owners publish synonyms/metrics into the semantic layer            |


See also: `[decisions/0001-product-direction.md](decisions/0001-product-direction.md)`.

---



## Problem you are solving

Users do not want to know schemas. They want outcomes:

1. **Lookup / filter** — “subscriptions expiring in ~2–3 weeks”
2. **Cross-table planning** — “can I take leave for this hike given my work calendar?”
3. **Guided decisions** — agent reminds them that meeting priority and active/passive participation matter
4. **Safe updates** — “drop priority on that sync” / “mark Netflix as not interested — content isn’t worth it”
5. **Warehouse-grade analytics** — “which categories are hurting margin this fiscal quarter?”, “what’s the 30-59 → 90+ roll rate?”, “is the sales mart safe to report on?” — where the hard part is grain, fiscal calendars, point-in-time dimensions, and freshness, not the SQL syntax

OTF already solves “read the *right* data files.” The agent solves “ask the *right* question, produce the *right* SQL, and only mutate when the user clearly intends it.”

---



## How OTF fits (correct mental model)

OTF is **not** a database. It is a **table format + metadata protocol** on object storage (S3/ADLS/GCS):


| Layer          | What it is                                           | Who uses it                                  |
| -------------- | ---------------------------------------------------- | -------------------------------------------- |
| Catalog        | Namespaces, table pointers, access control hooks     | Glue, Nessie, Polaris, Unity, Hive Metastore |
| Table metadata | Schema, partitions, snapshots, stats, file manifests | Iceberg / Delta / Hudi                       |
| Data files     | Parquet/ORC/Avro                                     | Query engines                                |
| Query engine   | Parses SQL, plans with metadata pruning, executes    | Trino, Spark, DuckDB, Flink, StarRocks, …    |


Your agent sits **above** catalog + metadata, and **calls** the query engine. It should almost never invent file paths or scan raw Parquet itself.

### Metadata trees (why pruning works)

- **Iceberg:** catalog → metadata JSON → manifest list → manifests (min/max stats) → data files  
- **Delta:** `_delta_log` + checkpoints (stats in add actions)  
- **Hudi:** timeline + metadata table / indexes (strong for upserts/CDC)

**v1 format choice:** Iceberg (engine-agnostic). Delta/Hudi later via catalog abstraction or UniForm/XTable if needed.

---



## Tenancy: personal now, SaaS-ready seams

Design personal v1 with **hard boundaries** that become tenant walls later:

```
identity.user_id          →  later: (tenant_id, user_id)
catalog.namespace         →  later: tenant-scoped namespaces
rag.index_name            →  later: per-tenant vector collection
control_db rows           →  later: tenant_id on every table + RLS
query engine principal    →  later: per-tenant role / warehouse
glossary.owner            →  already data-owner scoped; map to tenant data stewards
```

**Do not** special-case “single user” in business logic. Treat v1 as `tenant_id = personal` with one user.

---



## Proposed architecture (4 planes)

```
┌─────────────────────────────────────────────────────────────┐
│  Conversation plane  (chat UI, session, persona/skills)     │
└────────────────────────────┬────────────────────────────────┘
                             │
┌────────────────────────────▼────────────────────────────────┐
│  Agent plane                                                 │
│  - Intent / domain router (lookup | planner | updater)       │
│  - Clarifying questions                                      │
│  - SQL generation + validation                               │
│  - Tools: catalog, RAG, explain, execute_read, propose_write │
└───────────┬───────────────────────────────┬─────────────────┘
            │                               │
┌───────────▼──────────────┐   ┌────────────▼─────────────────┐
│  Semantic / RAG plane    │   │  Execution plane             │
│  - Session table set     │   │  - Query engine (DuckDB/…)   │
│  - Schema + comments     │   │  - OTF catalog (Iceberg)     │
│  - Owner glossary        │   │  - Write allow-list + confirm│
│  - Sample values (safe)  │   │  - Result / mutation audit   │
│  - Join hints / metrics  │   └──────────────────────────────┘
└──────────────────────────┘
```

**Key design choice:** RAG is for *semantics and discovery*; the query engine + OTF is for *truth, pruning, and commits*. Do not put row-level business data into RAG unless curated and tiny.

---



## What belongs in RAG vs what does not



### Put in RAG / semantic index


| Asset                                     | Owner                | Why                                   |
| ----------------------------------------- | -------------------- | ------------------------------------- |
| Table/column names + types                | Catalog              | Ground SQL generation                 |
| Column comments / descriptions            | Data owner           | “expiry_date means …”                 |
| Partition keys + transform                | Catalog              | Prefer partition-friendly filters     |
| PK / FK / join candidates                 | Data owner           | Multi-table planning                  |
| Business glossary synonyms                | **Data owner**       | “sub” → `subscriptions`               |
| Metric definitions                        | **Data owner**       | “margin of expiry” → date math        |
| Allowed enums / sample distincts (capped) | Catalog + owner      | Disambiguate status codes             |
| Write allow-list metadata                 | Data owner           | Which columns may be updated by agent |
| Domain playbooks / skills                 | Product + owner tags | Planner vs subscription helper        |




### Do **not** dump wholesale into RAG


| Asset                              | Why                                       |
| ---------------------------------- | ----------------------------------------- |
| Full row data                      | Cost, privacy, staleness; use SQL instead |
| Every file manifest / blob path    | Query engine’s job                        |
| Historical snapshots of all tables | Noise; fetch on demand                    |
| Secrets, tokens, PII samples       | Compliance risk                           |




### Session scoping (hybrid)

1. **Catalog index (cold):** table name, owner, tags, short description — always available.
2. **Session graph (warm):** rich pack for tables in play (+ one-hop join neighbors).
3. **On-demand deepen:** stats / samples only when ambiguity or SQL failure needs them.

---



## Read path vs controlled write path (v1)



### Reads (default)

`propose_sql` → validate schema → optional EXPLAIN → `execute_read` → narrate.

### Writes (explicit, gated)

Examples the product must support:

- Lower meeting priority / mark skippable after planner discussion  
- Mark a subscription `interest = 'not_interested'` because content quality is poor

**Write protocol:**

1. Agent proposes a **diff** (natural language + SQL `UPDATE`/`MERGE`)
2. Show before/after for affected rows (SELECT first)
3. User confirms (“yes, update those two”)
4. `execute_write` only if:
  - statement is UPDATE/MERGE (no DROP/DELETE TABLE in v1 unless separately allow-listed)
  - target table/columns are on the **data-owner write allow-list**
  - row predicate is keyed (primary key or narrow filter — no unbounded updates)
5. Audit: SQL, row count, before snapshot id, after snapshot id (Iceberg time travel)

UX copy: *“This will update 2 rows in* `work_meetings`*. Confirm?”*

---



## Agent skills (expand with scenarios)

Same stack, different skills selected from **owner tags + user intent**:


| Skill                                | Example tables                                                                                             | Behavior                                                                                                                                      |
| ------------------------------------ | ---------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| Subscription helper                  | `subscriptions`                                                                                            | Expiry windows; optional write: not interested / cancel intent                                                                                |
| Leave / life planner                 | `meetings`, `hiking_events`, `leave`                                                                       | Rank options; optional write: meeting priority                                                                                                |
| **Retail merchandising analyst**     | `fact_sales_line`, `dim_product_scd2`, `dim_store`, `dim_date`, `fact_inventory_snapshot`, `dim_promotion` | Margin and markdown analysis on a star schema; fiscal calendar, point-in-time SCD2, semi-additive inventory; optional write: promotion status |
| Cash runway                          | `accounts`, `bills`, `income`                                                                              | Runway days; which bill to defer                                                                                                              |
| **Banking portfolio / risk analyst** | `fact_account_daily_snapshot`, `fact_delinquency_monthly`, `dim_customer_scd2`, `fx_rate_daily`            | Balances, delinquency roll rates, as-of FX, IFRS 9 staging; read-only (regulatory reporting input)                                            |
| Travel energy mode                   | `meter`, `thermostat`, `trips`                                                                             | Away-mode plan; optional write: thermostat schedule                                                                                           |
| **Warehouse operations engineer**    | `pipeline_run`, `table_freshness_sla`, `dq_check_result`, `dq_exception`, `table_lineage_edge`             | “Is this table trustworthy right now?”; SLA breaches, lineage walk, cost; optional write: expiring DQ waiver, backfill request                |
| Generic analyst                      | anything else                                                                                              | Clarify grain/filters; never invent columns                                                                                                   |


Full conversation scripts: `[scenarios/README.md](scenarios/README.md)` (S1–S7). S3, S5, and S7 are the enterprise analytics / data-engineering tracks; the rest exercise the personal lake.

---



## Query engine / control plane


| Role       | v1 (personal)                                         | SaaS extension                           |
| ---------- | ----------------------------------------------------- | ---------------------------------------- |
| Format     | Iceberg                                               | Iceberg (+ UniForm/XTable if needed)     |
| Engine     | DuckDB or Spark SQL (latency OK)                      | Trino / StarRocks / warehouse per tenant |
| Catalog    | Local / Nessie / Polaris single                       | Per-tenant namespaces + IAM              |
| Control DB | Postgres: sessions, audit, prefs                      | Same schema + `tenant_id` + RLS          |
| Glossary   | Data-owner curated in control DB + catalog properties | Tenant stewards / ownership roles        |


Personal UX may show: *“Query took 18s. In a multi-user deployment we can switch to a faster interactive engine.”*

---



## Integration method (concrete)

1. **Catalog connector** — list tables; fetch schema, properties, snapshots, write allow-list props.
2. **Semantic builder** — schema + **data-owner glossary** → embeddings + schema cards.
3. **Agent tools:**
  - `list_tables` / `describe_table`
  - `search_semantics(query)`
  - `propose_sql` → validate against schema
  - `explain_sql`
  - `execute_read` (timeout, max rows)
  - `propose_write` → preview SELECT + UPDATE/MERGE
  - `execute_write` (confirm token, allow-list, keyed predicate)
  - `ask_user` (structured clarification)
4. **Policy gate** — ACL, cost estimate, forbidden DDL, unbounded writes.
5. **Narrate** — results or mutation summary; never invent rows.

---



## Corner cases & bottlenecks



### Correctness / trust

- Ambiguous columns → one sharp clarification  
- Hallucinated joins → FK or user confirm  
- Schema drift → invalidate session RAG on catalog version change  
- Write ambiguity (“that meeting”) → resolve to primary keys before mutate



### Security

- Execute as user’s principal  
- Writes only on allow-listed columns  
- Sanitize metadata (prompt injection via comments)  
- Audit every read SQL and every mutation (Iceberg snapshot ids)



### Performance (relaxed for personal v1)

- Show progress / stage (“planning… scanning…”)  
- Document SaaS path to interactive engines  
- Still use LIMIT on exploratory reads



### Product / UX

- Visible working set of tables + assumptions  
- Writes always confirm  
- Glossary edits are **data-owner** workflows, not casual chat mutations (unless owner identity)

---



## Suggested MVP path

1. Iceberg + DuckDB (or Spark) + Postgres control plane
2. Hybrid RAG (catalog lite + session warm)
3. Seven domain scenarios as eval suite (S1–S7) — four personal, three enterprise (retail, banking, warehouse ops)
4. Read path solid → add confirm-gated writes on 2–3 allow-listed columns
5. Measure: SQL success, clarification quality, write confirm accept rate, zero unbounded updates

---



## Open decisions (remaining)

1. Iceberg-only for how long before Delta/Hudi?
2. Which columns are write-allow-listed in the personal demo dataset?
3. Soft-delete vs hard UPDATE for “not interested”?
4. Local object store (MinIO) vs cloud bucket for the personal lake?

---



## Repo layout

```
sdlc/otf-agentic-sql/
  README.md
  CHANGELOG.md                        ← v1.0 freeze record + v1.1 backlog
  scenarios/README.md                 ← v1.0 archive S1–S7 (demoted for POC)
  scenarios/enterprise-retail-e1-e8.md ← **POC primary** eval (E1–E8)
  decisions/0001-product-direction.md
  decisions/0002-freeze-v1.md
  decisions/0003-v1-engineering-defaults.md  ← Accepted (Ollama, MinIO, DuckDB)
  decisions/0004-enterprise-data-poc.md      ← Accepted (TPC-DS retail)
  slides/…
  architecture.md
  sdlc-context/plans/otf-agentic-sql/
  generated-docs/hld/otf-agentic-sql/HLD.md
  generated-docs/lld/otf-agentic-sql/LLD.md
```

