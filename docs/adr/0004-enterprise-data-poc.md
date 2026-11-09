# ADR 0004 — Enterprise retail domain on open TPC-DS data

**Status:** Accepted  
**Date:** 2026-09-03  
**Related:** [ADR 0001](0001-product-direction.md), [ADR 0003](0003-v1-engineering-defaults.md), [scenarios E1–E8](../scenarios/e1-e8.md), [HLD §8](../design/HLD.md#8-data-design)

## Context

The first design centred on a personal data lake with a mixed set of personal and enterprise scenarios. Review feedback asked for a broader enterprise use case: a clear business context, well-defined schemas, millions of rows, 5–10 realistic scenarios with SQL, and an open, on-premises data path to validate natural language → SQL → execution end to end.

## Decision

1. **Domain:** retail decision support (merchandising, store operations, promotions, light finance).
2. **Data:** generate TPC-DS-shaped data synthetically and curate a business-named mart; raw TPC-DS names never reach the user.
3. **Scale:** SF1-scale (~5.3M rows) for demos and live evaluation; TINY for CI; SF10 optional.
4. **Scenarios:** eight retail conversations (**E1–E8**) with golden SQL are the acceptance suite.
5. **Personal-lake scenarios:** retired.
6. **Agent architecture** (four planes, glossary ownership, confirm-gated writes, Iceberg audit) is unchanged; only the warehouse and the evaluation suite change.

## Consequences

- The data pack (mart, column dictionary, glossary) comes before agent polish.
- Other domains (banking, warehouse operations) are future data packs; do not mix two full domains in one evaluation.
