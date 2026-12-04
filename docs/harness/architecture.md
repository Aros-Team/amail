# Harness Architecture

> How verification and work tracking are wired in Amail. The product architecture
> is in `docs/planning/architecture.md`.

---

## 1. Two layers

| Layer | Owns | Lives in |
| --- | --- | --- |
| User stories | What the user wants, in the user's words | `BACKLOG.md` |
| Execution | Activities and tasks for the **selected** story | `activities.json` |

Stories do not contain activities. Activities carry `storyId`; that is the only
relationship. A story selected today produces activities today.

## 2. Stages

`.harness/state.json` records the stage:

```json
{
  "project": "amail",
  "description": "Aros mail system",
  "stage": "planning",
  "startedAt": null,
  "approvedBy": null
}
```

- `planning` → `development` only through `--start-dev --user-approved`.
- There is no way back. Planning documents remain editable.
- The stage is tracked in git: it is a project decision, not session noise.

## 3. Files

| File | Role | Tracked |
| --- | --- | --- |
| `BACKLOG.md` | User stories | yes |
| `activities.json` | Activities of the active story | no |
| `.harness/state.json` | Stage | yes |
| `.harness/schedule.json` | Computed batches | no |
| `.harness/claims/*.json` | Active executor claims | no |
| `.harness/approvals.json` | Recorded user approvals | no |
| `progress/current.md` | Live session | no |
| `progress/history.md` | Durable record | yes |

## 4. Engine

`scripts/harness.py`:

- reads the stage;
- selects the gate set;
- runs independent gates with parallel subprocesses;
- computes batches from `dependsOn` + `touches`;
- validates the backlog and the activity plan;
- enforces the touches boundary with `git status`;
- refuses to pass a story without recorded approval.

`scripts/harness_lib.py` holds the pure logic: backlog parsing, plan validation,
scheduling, claim checks, mode resolution. It is covered by
`uv run pytest -q scripts/test_harness_lib.py`.

## 5. Plugin

`.opencode/plugins/harness-guard.js` is the mechanical guard:

1. In `planning`, source and test edits are rejected.
2. During a batch, `activities.json`, `BACKLOG.md`, `progress/` and `.harness/`
   are read-only.
3. An executor can only write inside the union of the claimed activities'
   `touches`.
4. Edits are blocked until every activity in the batch is claimed, which is what
   forces parallel execution.

The plugin does not replace the harness. It guards the protocol; the harness
proves the work.

## 6. Quality gates

| Gate | Command | Step |
| --- | --- | --- |
| format | `uv run ruff format --check .` | all |
| lint | `uv run ruff check .` | all |
| type | `uv run ty check` | iteration, activity, story |
| test | `uv run pytest -q` | iteration (targeted), activity (targeted), story (all) |
| build | `uv build` | story |
| docsgen | `uv run mkdocs build --strict` | activity, story |
| structure | engine rules in `scripts/harness.py` | all |

Gate policy: `docs/harness/verification.md`. Workflow:
`docs/harness/development.md`.

CI runs the same gates directly (Ruff, ty, compileall, pytest) and does not call
the harness.

## 7. Layout

```text
scripts/
├── harness.py
├── harness_lib.py
├── test_harness_lib.py
└── build_harness.py
.harness/
├── state.json
├── schedule.json
├── claims/
└── approvals.json
.opencode/
├── agent/
└── plugins/harness-guard.js
```

## 8. Design rules

- The harness enforces the project's rules; it does not invent them.
- A gate exists only if a failure catches a bug the other gates miss.
- The fast path must be the easy path: `--fast` for editing, `--activity` and
  `--story` for closing.
- A false green is worse than a false red. A missing gate says `[SKIP]`; it
  never pretends to have run.
