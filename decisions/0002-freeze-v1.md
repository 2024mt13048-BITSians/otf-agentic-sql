# ADR 0002 — Freeze the v1.0 design baseline

**Status:** Accepted  
**Date:** 2026-08-19  
**Supersedes:** nothing · **Related:** [ADR 0001](0001-product-direction.md)

## Context

The v1 direction (tenancy, mutability, latency, glossary ownership) was locked in ADR 0001, and the eval suite now covers both personal-lake scenarios and three enterprise analytics scenarios (retail merchandising, retail banking, warehouse operations). The design documents were still being edited continuously, which makes them unreviewable: reviewers cannot tell which version they read, and estimates drift with every wording change.

## Decision

Freeze the current documents as **v1.0**, a named baseline for review, estimation, and stakeholder communication.

1. The frozen set is `README.md`, `scenarios/README.md`, ADRs 0001 and 0002, and the 7-slide outline deck under `slides/`.
2. Corrections to v1.0 are limited to factual errors and typos. Anything that changes scope, schema, or the agent protocol goes to the v1.1 backlog in `CHANGELOG.md`.
3. The deck is the communication artifact and must not drift from the documents: if a document changes, the corresponding slide changes in the same edit.
4. Implementation (`architecture.md`, connectors, dataset) begins against this baseline rather than against a moving target.

## Consequences

- Reviewers and stakeholders cite a version, not a timestamp.
- The eval suite S1–S7 is fixed, so agent quality can be measured against a stable target instead of a rewritten one.
- New ideas accumulate visibly in the v1.1 backlog rather than silently reshaping v1.
- The repository is not yet under version control; the freeze is currently document-level. Initializing git and tagging `v1.0` would make it enforceable.
