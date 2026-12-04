# CHECKPOINTS — Final State Evaluation

> Judge the destination, not the path. A human or an agent should be able to
> decide whether the project is healthy from these boxes.

## C1 — Stage is coherent

- [ ] `.harness/state.json` has `planning` or `development`.
- [ ] If `development`: `startedAt` and `approvedBy` are set.
- [ ] No command was used to return to planning.
- [ ] Planning artifacts exist and are not placeholders.

## C2 — The work registry is honest

- [ ] `BACKLOG.md` parses; statuses are valid.
- [ ] At most one story is `active` and one is `awaiting-approval`.
- [ ] Every activity has a `storyId` that exists in the backlog.
- [ ] `dependsOn` has no cycles and no cross-story edges.
- [ ] Every activity has `touches` and at least one task.
- [ ] No activity exists for a story that was never selected.

## C3 — Execution respected the protocol

- [ ] Every activity was claimed before editing.
- [ ] A batch of N ran with N executors.
- [ ] No file outside the batch's `touches` changed.
- [ ] Activity verification ran after the executor returned, not concurrently.
- [ ] State files were written only by the orchestrator, between batches.

## C4 — Documentation is real

- [ ] Every public symbol has a docstring.
- [ ] The documentation generator runs: `uv run mkdocs build --strict`.
- [ ] Generated output (`site/`) is not edited or committed.
- [ ] Every decision taken has an ADR, indexed and numbered.
- [ ] `docs/planning/architecture.md` and the C4/sequence diagrams match reality.
- [ ] `docs/planning/contracts.md` matches the contract tests.

## C5 — Verification is honest

- [ ] `uv run python scripts/harness.py --fast` is green.
- [ ] The story gate was run once for evidence and once after approval.
- [ ] `uv run pytest -q` ran the tests it claims to run.
- [ ] `uv build` succeeds.
- [ ] No gate was skipped silently; skipped gates printed `[SKIP]`.
- [ ] `uv run pytest -q scripts/test_harness_lib.py` is green.

## C6 — Closure is real

- [ ] The story is `done` only with a recorded user approval.
- [ ] `progress/history.md` has the story entry with the approval.
- [ ] `activities.json` is cleared or holds the next story's plan.
- [ ] No secrets, credentials, generated output or session state are tracked.
- [ ] No suspicious untracked files.

---

**How to use this file:** go through C1–C6. Any empty box blocks closure. An
agent may prepare the evidence; only the user checks the approval boxes.
