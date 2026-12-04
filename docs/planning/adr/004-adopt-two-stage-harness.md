# 004 — Adopt the two-stage harness

- **Status:** accepted
- **Date:** 2026-12-04
- **Activity:** harness migration (pre-development)
- **Deciders:** Jorge

## Context

The repository used a single-stage harness: a Python script with serial gates,
typed activities with `acceptance` and `agent` fields, an agent reviewer, and no
written foundation. That model had three costs:

- review was a full agent run that still did not carry the user's judgment;
- TDD was applied to requirements that were not understood yet;
- independent activities were executed serially, and the documentation lived
  outside the code.

The codebase already exists (a FastAPI email microservice with 87 tests), so the
foundation has to be reconstructed from the code rather than invented.

## Decision

Adopt the two-stage harness:

1. **PLANNING** produces `docs/planning/**`, the C4 and sequence diagrams, the
   ADRs and a coarse `BACKLOG.md`. No code, no tests.
2. **DEVELOPMENT** derives activities from the selected story only, schedules
   them in parallel batches by `dependsOn` + `touches`, documents first (ADR +
   docstrings), applies TDD inside the story, and closes only with recorded user
   approval.
3. A documentation generator is mandatory: MkDocs + mkdocstrings, built with
   `uv run mkdocs build --strict`; `site/` is build output.
4. The `harness-guard` plugin enforces the planning lock, batch claims and write
   scope.
5. CI does not run the harness. The harness is a local, agent-facing protocol;
   CI keeps running the gates directly (Ruff, ty, compileall, pytest).

## Alternatives considered

| Alternative | Why not |
| --- | --- |
| Keep v1 and add planning docs | The old levels and reviewer survive; two workflows compete |
| Adopt the model only for new modules | The inconsistency becomes permanent |
| Pre-decompose the whole backlog during migration | Repeats the failure mode the model exists to prevent |
| Run the harness in CI | The harness models user approval and local batches; CI cannot represent them |

## Consequences

- **Positive:** user-owned decisions, less review time, real parallelism,
  documentation that follows the code, and a single stage-aware entry point.
- **Negative:** the foundation had to be reconstructed and approved before any
  new work; the old Python harness and the reviewer role are removed.
- **Follow-up:** keep `docs/planning/` and the diagrams current; retire any stale
  reference to `scripts/harness.py`.

## Migration notes

- `progress/history.md` is preserved; old activities are archived in `/tmp` and
  not imported.
- Reconstructed planning documents are labelled with their reconstruction date
  (2026-12-04).
- There was no in-flight activity at migration time; the backlog starts with the
  pending second-provider story.
