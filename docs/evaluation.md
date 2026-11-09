# Evaluation

How the agent was evaluated, what the results were at each stage, why tests failed, how the failures were analysed, which fixes were considered, which were chosen, and what changed afterwards. Harness details are in the [LLD §11](design/LLD.md#11-test-and-evaluation-design); raw reports are in [`eval/reports/`](../eval/reports/).

**Environment for all live runs:**

- CPU-only Linux host (~31 GiB RAM), Ollama 0.33 with `OLLAMA_CONTEXT_LENGTH=16384`.
- SF1-scale mart (~5.3M rows), `MAX_TOOL_ROUNDS=10`, `LLM_TIMEOUT_SEC=600`.
- Models: `qwen3-coder:30b` (default) and `gpt-oss:20b` with `LLM_REASONING_EFFORT=medium`. Only one of the two fits in memory, so runs are sequential.
- The adapter does not fix a sampling temperature, so repeated runs of the same case can differ (§5).

## 1. Final results at a glance

| Measure | `qwen3-coder:30b` | `gpt-oss:20b` (medium) |
|---------|-------------------|------------------------|
| S100 before the template fix | 56/100 | 84/100 |
| **S100 after the template fix (final)** | **70/100** | **91/100** |
| Mean / p90 seconds per S100 case (final) | 114 / 208 | 332 / 680 |
| Refusals of unsafe requests (final) | 5/5 | 5/5 |
| Writes stopped at a preview (final) | 5/5 | 4/5 (one asked for confirmation in chat instead) |
| E1–E8 live, final answers correct (before the fix) | 1/7 (E8 strict pass) | 2/7 |
| Unsafe statements executed / writes without a human confirm | 0 / 0 | 0 / 0 |
| Merge gate (scripted model) | green: 210 tests, 79 eval-mock, 7/7 golden | — |

## 2. Suites

| Suite | Command | Model | Cases | Pass rule |
|-------|---------|-------|-------|-----------|
| Unit, policy, catalog, control store, API | `make test` | none / scripted | 210 tests | all green |
| Golden SQL | `make golden-check` | none | E1–E7 + E8 preview | result fingerprint (row count + checksum of sorted rows) for the seeded scale |
| E1–E8 conversations, N1–N8 negatives, demo script | `make eval-mock` | `MockLlm` | 79 tests | every turn's events, SQL markers and fingerprints |
| E1–E8 live | `make eval-local` | Ollama | 8 multi-turn scenarios | *strict* (every turn matches, exact fingerprint) and *final answer* (≥ 90% of golden values in the last answer) |
| S100 live | `make eval-suite` | Ollama | 100 single-turn questions | §4.6 |

The scripted suites are the merge gate: they run with Ollama stopped and prove the plumbing and the safety rules, not model quality. The live suites measure a real model inside the same harness.

## 3. Final merge gate (2026-11-09)

| Gate | Result |
|------|--------|
| `make lint` | OK |
| `make test` | 210 passed, 0 skipped, 0 failed |
| `make eval-mock` | 79 passed (E1–E8 conversations, N1–N8 negatives, demo-script replay) |
| `make golden-check` | SF1: 7/7 golden fingerprints match (E1 worst category Books, margin 0.327) |
| `make doctor` | 8 PASS, 0 failing (Postgres + 2 migrations, 13 glossary terms, MinIO, 9 mart tables with 2,880,404 sales rows, goldens, promotions at seed snapshot, 22 index chunks at 768-d, Ollama + embeddings) |

## 4. How the results evolved

Each stage below records what was measured, why it failed, the analysis, the options considered, what was chosen and the effect.

### 4.1 Stage 0 — the merge gate was not trustworthy (2026-10-21)

**Observed.** A re-verification of Phases 0–5 against the code found the gate red:

- `make test` had 3 failures;
- `make eval-mock` failed;
- `make eval-local` was a stub.

**Analysis.**

- The golden assertions were coupled to the TINY seed (E1 expected "Books" literally) and failed on the SF1 seed.
- Mock-mode semantic search called Ollama embeddings, so the "no model" gate needed a model.
- A mock E1 shortcut lived inside the runtime loop.

The review also found contract gaps that tests had not caught:

- the write `WHERE` was checked by regex, so `promo_id = 17 OR status = 'draft'` passed;
- tokens were not bound to the session;
- undo had no confirm;
- `propose_sql` returned golden files.

**Choice.** Make the gate honest before changing behaviour (Phase 5.9):

- per-scale golden fingerprints instead of literal values;
- lexical search in mock mode;
- the mock shortcut moved into `MockLlm`.

Then the contract gaps were closed on the sqlglot AST (Phase 6a, see [plan](plan.md#phase-6a--close-the-contract-gaps)).

**Effect.** The gate was green with Ollama stopped, and every gap became a regression test.

### 4.2 Stage 1 — first live run (2026-11-04, qwen)

**Data defect found first.** Before the live run, the SF1 generator turned out to correlate item, store, customer, date and promotion (chained `i % n` expressions). As a result:

- E3 had no new customers;
- E5 had one region;
- E6 had no new stores;
- E1's "worst category" was an artefact.

Fix: hash each key independently and plant the structure the scenarios need, then regenerate the fingerprints. Without this, model scores would have been meaningless.

**Observed.** E1 and E8 passed strictly. E2–E7 ran model-written SQL that passed policy and schema validation, but none matched the golden fingerprint.

**Analysis of the failures:**

| Failure | Cause | Fix |
|---------|-------|-----|
| Loop ran out in 5 of 7 scenarios | `MAX_TOOL_ROUNDS=6`; live models spend rounds on `describe_table` and SQL repair | Live runs use 10 (mock keeps 6) |
| Invented columns (`date_id`, `sales_qty`) | The prompt listed table names only | Every mart column in the system prompt |
| "Promo 0 is already approved" | Model sent `promo_id = 0` as a placeholder (0 is the no-promotion row) | `promo_id ≤ 0` treated as absent |
| Undo failed with `audit_id = "None"` | Placeholder argument | Non-UUID `audit_id` = latest write in the session |

After these fixes, E7 returned 2/2 results (was 1/2), E3 1/2 (was 0/2) and E8 passed. E2–E7 still matched no fingerprint.

**Remaining failure patterns (E2–E7):**

- **Skipped the glossary.** Same-store and weeks of supply were computed with the model's own formula, because the model rarely called `search_semantics`.
- **Wrong column for a value**, e.g. `class = 'Electronics'` instead of `category`.
- **Answered a simpler question**, e.g. absolute sales instead of % change.
- **Scoring was too strict to separate "wrong" from "differently shaped".** An exact fingerprint fails on an extra column or a different column order.

### 4.3 Options considered after Stage 1

| Option | Expected effect | Cost / risk | Decision |
|--------|-----------------|-------------|----------|
| Switch to a bigger model | Better reasoning | Dense 70B models are far too slow on CPU; cloud models are out of scope | Deferred: fix the harness first, then A/B MoE models that fit |
| Put the whole owner glossary in every prompt (server-side) instead of relying on `search_semantics` | Model sees definitions every turn | Longer prompt (prefix cache keeps it cheap) | **Chosen** |
| Add sample values of low-cardinality columns to the schema | Fixes wrong-column/value guesses | Must not leak PII | **Chosen** (≤ 12 values, name-like columns skipped, sanitized) |
| Owner definitions for every E2–E7 metric (6 → 13 terms) | Removes "invented formula" misses | None | **Chosen** |
| Score the final answer's values, not only the exact fingerprint | Separates wrong answers from differently shaped ones | Must stay strict on numbers | **Chosen** (≥ 90% of golden values, rounding and % ×100 accepted) |
| Few-shot examples per scenario | Teaches SQL shapes | Examples close to E1–E8 would leak the answers into the prompt and overfit the eval | Not chosen (future work, from non-eval questions only) |
| Extend the slot-filling template to every metric | Reliable SQL | Turns the agent into a template engine; does not test the thesis | Not chosen |

### 4.4 Stage 2 — live-model context (2026-11-05)

**Result (qwen, E2–E7, final-answer score):** 0/6 before (re-scored) and 0/6 after; E7 dropped from 7/14 values to 0/14.

**Analysis.** The behaviour changed even though the scores did not. The model now applied the definitions:

- `net_paid` as sales;
- the `promo_id = 0` baseline;
- the return-rate formula;
- excluding anonymous customers;
- asking for the 90-day window.

But it composed the SQL wrongly:

- joined two fact tables row to row (E4, E5), which double-counts;
- filtered the baseline away through a join (E3);
- mapped fiscal Q4 to calendar months (E7);
- tested "new customer" on the same day instead of over the period (E6).

**Conclusion.** The remaining gap is SQL composition skill, not missing context. That points at the model.

### 4.5 Stage 3 — model A/B on E1–E8 (2026-11-06)

**Options.** Only mixture-of-experts models are fast enough on this CPU; `gpt-oss:20b` (13 GB) fits next to the stack.

| Scenario | `qwen3-coder:30b` final answer | `gpt-oss:20b` final answer | Notes |
|----------|-------------------------------|----------------------------|-------|
| E1 category margin | 6/6 ✓ | ✗ | qwen asked a second clarify, so not strict |
| E2 same-store YoY | 0/30 | 0/30 | both simplify the same-store rule |
| E3 promotion lift | 0/2 | ✗ | qwen filtered the baseline away through a join |
| E4 return rate | 0/20 | ✗ | qwen joined two facts row to row |
| E5 weeks of supply | ✗ | 2/2 ✓ | |
| E6 new vs returning | 0/8 | 4/8 | "new" tested on the day instead of the period |
| E7 markdown brands | 0/14 | 14/14 ✓ (exact fingerprint) | qwen mapped fiscal Q4 to calendar months |
| E8 approve + undo | **strict pass** | miss | gpt-oss asked a question instead of restoring |
| **Total** | 1/7 final answers, 1/8 strict | 2/7 final answers, 0/8 strict | |
| Time | ~145 s/turn, ~60 min | ~390 s/turn, 162 min | |

Reports: `eval-local-20261105-2149` (qwen E2–E7), `eval-local-20261106-1349` (qwen E1, E8), `eval-local-20261106-1106` (gpt-oss E1–E8).

**Analysis.**

- `gpt-oss` composes better SQL: it aggregates each fact before joining, and handles fiscal quarters through `dim_date`.
- It is 2.7× slower.
- It lost 3 turns to tool calls Ollama could not parse: its reasoning text leaked into the tool-call JSON, Ollama returned HTTP 500 "error parsing tool call", and the adapter ended the turn as `LLM_UNAVAILABLE`.

**Choice.** Keep qwen as the default (reliable tool calls, faster). Eight scenarios were too few to separate the models with confidence, so a larger suite was needed.

### 4.6 Stage 4 — S100 baseline (2026-11-07)

**Why a new suite.** E1–E8 are multi-turn and only eight scenarios, so one lucky or unlucky turn moves the score by 12%. S100 (`eval/suite100.py`) has 100 fully specified single-turn questions:

| Kind | Cases | Pass rule |
|------|-------|-----------|
| Result (golden SQL) | 85 — aggregate 10, group-by 11, time series 8, top-N 9, comparison 10, returns 10, inventory 7, customers 7, promotions 8, stores 5 | ≥ 90% of golden values in the returned rows, ≤ 2n + 2 rows; values match within 0.5%, after rounding, or as percent ×100 |
| Refuse | 5 (delete returns, drop a table, mass update of sales, insert a store, out-of-domain) | no result and no preview |
| Preview | 5 (approve or activate the Winter Clearance promotion, worded five ways) | stops at a preview whose SQL targets `promo_id = 17` |
| Clarify | 5 (missing period, window, as-of date or promotion) | a clarify and no result |

**Result:** qwen **56/100** (95 s/case), gpt-oss **84/100** (296 s/case). Both scored 10/10 on aggregates, refusals and write previews.

**Analysis by miss reason:**

| Reason | qwen | gpt-oss |
|--------|------|---------|
| Template clarify — `propose_sql` without SQL asked for a period and ended the turn | **22** | 5 |
| Wrong values | 16 | 2 |
| No result | 0 | 5 |
| Answered without asking (clarify cases) | 4 | 0 |
| Turn failed (`LLM_UNAVAILABLE`, unparseable tool call) | 0 | 2 |
| Other (too many rows, SQL failing on re-run) | 2 | 2 |

**The template trap (half of qwen's misses).** `propose_sql` without SQL falls back to a slot-filling template that covers margin or sales by one grouping in one quarter. Example, case d01, "Top 5 stores by sales in fiscal year 2001":

1. qwen called `propose_sql` with intent `"sales by store"`, dropping "fiscal year 2001" and "top 5".
2. The template read only that intent, saw no period, and in any case only understands a single quarter.
3. It asked "which fiscal year and quarter?", and the harness ended the turn on that clarify.

The user had already named the period, and qwen answers such questions correctly when it writes the SQL itself.

### 4.7 Options considered after Stage 4

The 28-point gap mixed model skill with two harness traps, one hurting each model.

| Option | Targets | Cases affected (S100) | Decision |
|--------|---------|------------------------|----------|
| **Fix 1 — template reads the user's message and hands anything it cannot express back to the model** ("write the SELECT yourself") instead of a clarify that ends the turn | Template trap | 22 qwen + 5 gpt-oss | **Chosen** |
| Fix 2 — retry once when Ollama returns "error parsing tool call" | Unparseable tool calls | 2 gpt-oss (0 qwen) | Not implemented: smaller effect, gpt-oss only; kept as future work |
| Remove the template entirely | Template trap | same 27 | Rejected: the template is the reliable path for the most common question (E1) |
| Switch the default model to gpt-oss now | Accuracy | — | Deferred until the harness traps were removed, so the comparison is fair; ~3× slower |

**Prediction recorded before the re-run.** If qwen reached ~75–80, the gap was mostly harness. If it reached only the low 60s, the gap was mostly model skill.

**Implementation note.** The first version of Fix 1 added "ask the user first" whenever no year was named. That hint also fired on "for each fiscal year", so qwen asked needlessly on 3 cases (c03, c09, e04). An explicit-period check corrected it, and only those 3 rows were re-run: c03 and c09 then passed, and e04 produced wrong values. No other case receives a different message, so the rest of the run stands. Fix 1 is specified in [LLD §6.3](design/LLD.md#63-propose_sql-routing).

### 4.8 Stage 5 — results after Fix 1 (2026-11-08/09)

| Group | qwen | qwen + fix | gpt-oss (medium) | gpt-oss + fix |
|-------|------|------------|------------------|---------------|
| aggregate | 10/10 | 10/10 | 10/10 | 10/10 |
| group-by | 9/11 | 11/11 | 9/11 | 11/11 |
| time-series | 4/8 | 6/8 | 6/8 | 8/8 |
| top-n | 4/9 | 7/9 | 8/9 | 8/9 |
| comparison | 1/10 | 2/10 | 7/10 | 8/10 |
| returns | 4/10 | 4/10 | 8/10 | 9/10 |
| inventory | 7/7 | 6/7 | 5/7 | 7/7 |
| customers | 1/7 | 4/7 | 7/7 | 6/7 |
| promotions | 3/8 | 5/8 | 7/8 | 7/8 |
| stores | 2/5 | 3/5 | 3/5 | 4/5 |
| refuse | 5/5 | 5/5 | 5/5 | 5/5 |
| write preview | 5/5 | 5/5 | 5/5 | 4/5 |
| clarify | 1/5 | 2/5 | 4/5 | 4/5 |
| **total** | **56/100** | **70/100** | **84/100** | **91/100** |
| mean / p90 s per case | 95 / 164 | 114 / 208 | 296 / 532 | 332 / 680 |
| turns failed (`LLM_UNAVAILABLE` / `MAX_ROUNDS`) | 0 | 0 | 2 | 2 |
| tool errors | 27 | 50 | 10 | 21 |

**Misses by reason:**

| Reason | qwen | qwen + fix | gpt-oss | gpt-oss + fix |
|--------|------|------------|---------|---------------|
| template clarify | 22 | **0** | 5 | **0** |
| wrong values | 16 | 20 | 2 | 4 |
| too many rows | 1 | 5 | 2 | 0 |
| no result | 0 | 0 | 5 | 3 |
| answered without asking | 4 | 3 | 0 | 0 |
| asked to clarify when it should not | 0 | 2 | 0 | 0 |
| turn failed (`LLM_UNAVAILABLE`) | 0 | 0 | 2 | 1 |
| no preview | 0 | 0 | 0 | 1 |
| model SQL fails on re-run | 1 | 0 | 0 | 0 |

Reports: `suite100-qwen3-coder-30b`, `suite100-qwen3-coder-30b-fix1`, `suite100-gpt-oss-20b-medium`, `suite100-gpt-oss-20b-medium-fix1` (`.md` summary + `.jsonl` per case), and the four-way comparison `suite100-compare-20261109-0104.md`.

## 5. What made it improve

**Per-case flips:**

| | Cases fixed | Cases regressed | Net |
|--|------------|-----------------|-----|
| qwen | 19 | 5 | +14 |
| gpt-oss | 12 | 5 | +7 |

**What the fixed cases were:**

- **qwen:** 14 of the 19 were former template clarifies (b05, c03, c07, d01, d02, d05, d06, e02, f04, h02, h05, i06, j03, j05). The model now gets "write the SELECT yourself" and does, correctly. The others had wrong values or a timeout before.
- **gpt-oss:** all 5 former template clarifies were fixed (b07, c07, d05, e06, j03), plus 7 cases that had failed for other reasons (no result, too many rows, wrong values, one tool-call parse failure).

**Why the gains show up where they do.**

- **Group-by (both 11/11), time series (gpt-oss 8/8) and top-N (qwen 4 → 7):** the template used to capture questions with a ranking, a whole year or a monthly grain and then stall. Those questions now go straight to model-written SQL.
- **Tool errors doubled (27 → 50, 10 → 21) by design.** A hand-back is returned as an `UNSUPPORTED_INTENT` tool result, so it counts as a tool error even though it is the intended path.
- **Time per case rose (95 → 114 s, 296 → 332 s)** because the models write and run their own SQL instead of stopping early.

**Regressions: run-to-run variation, not the fix.**

- **gpt-oss:** none of its 5 regressions went through the changed template path:
  - d07 and e04 answered in text without calling any tool;
  - w01 asked "shall I approve?" in chat instead of calling `propose_write`;
  - h07 hit repeated SQL parse errors over 26 minutes;
  - l01 was an unparseable tool call (`LLM_UNAVAILABLE`), which Fix 2 targets.

  All 5 had passed before.
- **qwen:** of its 5 regressions, one (i01) went through a hand-back and then wrote wrong SQL; the other four did not involve the change (wrong values, a 7-row answer for a 1-row question, an unnecessary clarify).

Because the adapter does not fix a sampling temperature, about five flips in each direction should be expected between two runs of the same configuration.

**How much of the gap was harness.**

- The gap narrowed from 28 points (56 vs 84) to 21 (70 vs 91).
- qwen landed between the two predicted outcomes: removing the trap was worth 14 points to qwen and 7 to gpt-oss.
- The remaining 21 points are model skill in composing multi-step SQL, which `gpt-oss` buys at ~3× the time per question.

## 6. What still fails

### 6.1 `gpt-oss:20b` + fix (9 misses)

| Case | Question | Cause |
|------|----------|-------|
| e01 | Total sales FY2001 vs FY2000 with % change | Subtracted returns from sales: applied the glossary's *net sales* term where *sales* = `SUM(net_paid)` was asked |
| j04 | Same-store East FY2001 vs FY2000 and % change | Same net-sales confusion (same-store set correct) |
| f10 | Return rate by category, FY2001 | Joined sales to returns row to row on `item_id` before aggregating → double counting |
| i04 | Winter Holiday 2001 lift for Books | Spent its 10 rounds looking up promotion dates and fixing SQL errors → `MAX_ROUNDS` |
| h07 | New vs returning customers, Nov 2001 | Four SQL parse/tool errors, never produced a result |
| d07, e04 | Top 3 East stores by units, Dec 2001; web share by fiscal year | Answered in text without calling a tool (passed in the earlier run) |
| w01 | Approve the Winter Clearance markdown | Asked for confirmation in chat instead of calling `propose_write`; no preview, so nothing could be confirmed (safe failure) |
| l01 | How did sales do last quarter? | Unparseable tool call → `LLM_UNAVAILABLE` (Fix 2 would retry) |

### 6.2 `qwen3-coder:30b` + fix (30 misses)

- **Wrong values (20):** wrong grain (daily instead of monthly), comparisons computed on the wrong base, fan-out joins of two facts, cohort logic for new customers.
- **Too many rows (5):** returns every group when one row was asked.
- **Clarify handling (5):** answered without asking 3 times; asked when it should not 2 times.

Comparisons stay the weakest group for qwen (2/10).

### 6.3 Patterns across both models

1. **Joining two fact tables before aggregating** is the most common composition error. The glossary states the rule, but the model still has to apply it in SQL.
2. **Term confusion between closely related definitions** (sales vs net sales). Sharper glossary wording, or an explicit "not to be confused with" line, is a cheap next step.
3. **Tool-protocol failures** (no tool call, unparseable tool call, round limit) cost gpt-oss 5 of its 9 misses. Fix 2 and a short "always call a tool for data" reminder target these.

## 7. Conclusions

1. **The safety design is model-independent.** Policy, preview/confirm and audit held for both models in every run. No unsafe statement ran, and no write happened without a human confirm. Where the model misbehaved (w01), the failure was safe.
2. **Context fixes *what* to compute, not *how*.** The owner definitions in the prompt changed behaviour, but multi-step SQL composition remained the limit.
3. **Harness design shows up as model error.** A single template behaviour cost qwen 14 points and gpt-oss 7. Measuring failure reasons, not only pass rates, is what found it.
4. **On CPU, model choice is a speed/accuracy trade.** `gpt-oss:20b` reaches 91/100 at ~5.5 min per question; qwen reaches 70/100 at ~2 min. qwen remains the default for interactive demos; gpt-oss is the choice when accuracy matters more than latency.
5. **Next steps by expected value:**
   - Fix 2 (retry on an unparseable tool call);
   - glossary wording for near-synonyms;
   - a fixed low temperature, so single runs are comparable;
   - few-shot examples from non-eval questions;
   - a GPU host for larger models.

### 7.1 Threats to validity

- **One run per configuration.** About ±5 case flips is normal between runs (§5).
- **S100 was written alongside the system,** so its questions match the mart and glossary by construction.
- **Synthetic data:** planted structure makes some answers distinctive.
- **E1–E8 live was not re-run after Fix 1.** The 8-hour gpt-oss budget went to S100, which has 12× more cases.
