# ADR 0004 — Enterprise retail POC via open TPC-DS data

**Status:** Accepted  
**Date:** 2026-09-03  
**Accepted:** 2026-09-03 (manager feedback applied; POC proceeds)  
**Related:** [ADR 0001](0001-product-direction.md), [ADR 0002](0002-freeze-v1.md), [ADR 0003](0003-v1-engineering-defaults.md)  
**Detail:** [data-strategy.md](../sdlc-context/plans/otf-agentic-sql/data-strategy.md)  
**Scenarios:** [enterprise-retail-e1-e8.md](../scenarios/enterprise-retail-e1-e8.md)

## Context

Stakeholder / manager feedback asked for a broader enterprise use case: clear business context, well-defined schemas, millions of rows, 5–10 realistic scenarios with SQL, and an open-source / on-prem data path to validate NL → SQL → execution. The v1.0 freeze centered a personal-lake story with mixed personal and enterprise scenarios; that is too narrow for this POC narrative.

## Decision

1. **Primary POC domain:** retail / e-commerce decision support (merchandising, store ops, promo, light finance).  
2. **Data:** generate **TPC-DS** synthetically; curate a business-named mart (not raw TPC cryptic names in the UX).  
3. **Scale:** SF1 for development and demos; `TPC_DS_TINY` for CI; SF10 optional later.  
4. **Scenarios:** eight enterprise conversation scenarios (**E1–E8**) with golden SQL are the **primary** eval suite — see `scenarios/enterprise-retail-e1-e8.md`.  
5. **Personal scenarios (S1/S2/S4/S6) and banking/ops (S5/S7):** demoted to the v1.0 archive in `scenarios/README.md`; not POC acceptance.  
6. **Agent architecture** (four planes, glossary ownership, confirm-gated writes, Iceberg audit) **unchanged** — only the warehouse and eval suite change.

## Consequences

- Data pack and column dictionary are first-class before agent polish.  
- Implementation Phase 1 follows data-strategy + E1–E8.  
- v1.0 frozen docs keep S1–S7 as archive; POC points at the enterprise scenario file.  
- Banking / warehouse-ops domains remain future packs.

## If superseded

Pick an alternate open domain in a new ADR; do not mix two full domains in the first POC.
