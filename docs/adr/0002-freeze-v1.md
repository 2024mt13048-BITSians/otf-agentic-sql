# ADR 0002 — Freeze a v1.0 design baseline

**Status:** Superseded — the v1.0 document set was retired when the project moved to the retail domain ([ADR 0004](0004-enterprise-data-poc.md)); version control and `CHANGELOG.md` replace the document-level freeze  
**Date:** 2026-08-19

## Context

After ADR 0001, the design documents were still being edited continuously. Reviewers could not tell which version they had read, and estimates drifted with every wording change.

## Decision

Freeze the documents of the time as **v1.0**, a named baseline for review and estimation:

1. Corrections to v1.0 are limited to factual errors and typos.
2. Changes to scope, schema or the agent protocol go to a v1.1 backlog in `CHANGELOG.md`.
3. Implementation starts against this baseline rather than a moving target.

## Consequences

- Reviewers cite a version, not a timestamp.
- New ideas accumulate visibly in the backlog instead of silently reshaping v1.
- The freeze was document-level only; the repository under version control now provides the same guarantee with history.
