# Verification

> How Amail decides that work is correct. The harness is the executable source of
> truth; this document explains the policy.

---

## 0. The stage decides what can run

`.harness/state.json` holds the stage. It is one-way.

| Stage | Exists for | Cannot do |
| --- | --- | --- |
| `planning` | foundation, contracts, diagrams, backlog | code, tests, build, implementation |
| `development` | stories → activities → tasks | return to planning |

A development command in `planning` exits with `[BLOCKED]`. It is not silently
skipped: the agent must not believe it verified something it did not.

The plugin (`.opencode/plugins/harness-guard.js`) blocks source edits while in
planning, and blocks edits outside a claimed activity's `touches` during a batch.

---

## 1. Planning gates

| Gate | Proves |
| --- | --- |
| `planning-structure` | `docs/planning/{adr,c4,sequences}` exist |
| `backlog` | `BACKLOG.md` parses; statuses valid; max 1 active |
| `planning-docs` | foundation docs exist and are not placeholders |
| `puml` | every diagram has balanced `@startuml`/`@enduml` and content |
| `docsgen-config` | MkDocs is configured and `mkdocs.yml` exists |

Running `--start-dev` re-runs them; a red foundation cannot enter development.

---

## 2. Development gates

| Gate | Proves | Step |
| --- | --- | --- |
| `format` | `uv run ruff format --check .` is stable | all |
| `lint` | `uv run ruff check .` passes, including docstrings (`D`) | all |
| `type` | `uv run ty check` reports zero diagnostics | iteration, activity, story |
| `test` | `uv run pytest -q` (targeted during activities) | iteration (targeted), activity (targeted), story (all) |
| `build` | `uv build` produces the wheel | story |
| `structure` | tree/naming rules hold | all |
| `docs` | this document set exists and is not placeholder | iteration, activity, story |
| `docsgen` | `uv run mkdocs build --strict` | activity, story |
| `touches` | no changed file falls outside the batch's `touches` | activity |

Docstrings are enforced by Ruff rule group `D`; `docblocks` is therefore `null`.

---

## 3. Steps and commands

| Command | Step | Runs |
| --- | --- | --- |
| `uv run python scripts/harness.py --planning` | planning | planning gates |
| `uv run python scripts/harness.py --fast` | iteration | changed format/lint + structure |
| `uv run python scripts/harness.py` | iteration | changed format/lint + affected type + targeted tests + structure + docs |
| `uv run python scripts/harness.py --activity ACT-xx` | activity | iteration + docsgen + touches |
| `uv run python scripts/harness.py --story US-xxx` | story | all gates + build + full tests + docsgen + approval |
| `uv run python scripts/harness.py --explain` | — | prints the gate set, runs nothing |

Exit codes:

- `0` green.
- `1` failed.
- `3` story gates green but **user approval is missing**. This is the human
  boundary, not an error to bypass.

---

## 4. The story boundary

1. All activities of the story are `done`.
2. The story is `- status: awaiting-approval` in `BACKLOG.md`.
3. `--story` runs the full gate. If it exits `3`, present the evidence and ask.
4. On approval: `--approve-story US-xxx --by <name>`, then `--story` again.
5. Mark `done`; archive to `progress/history.md`; clear `activities.json`.

An agent can never approve. There is no reviewer role to outsource it to.

---

## 5. Parallelism

`--schedule` turns `dependsOn` + `touches` into batches:

- a batch is a set of pending activities whose dependencies are done and whose
  `touches` do not overlap;
- activities inside a batch run in parallel, one executor each;
- batches run sequentially.

Rules:

- A batch of N requires N executors launched in one message.
- Each executor claims before editing (`--claim`). The plugin blocks edits until
  all N claims exist.
- Activity verification is serial, after the executor returns.
- The `touches` check compares the working tree against its `HEAD` baseline, so
  every activity must be committed once it is green, before the next batch
  starts.

---

## 6. CI is not the harness

CI (`.github/workflows/release.yml`) runs the gates directly: Ruff check, Ruff
format check, `ty check`, compileall and pytest. It never invokes
`scripts/harness.py`: the harness models a local, agent-facing protocol with
story approval, which CI cannot represent. A green CI run is necessary but not
sufficient; the harness is the work protocol.

---

## 7. Documentation as a system

- Planning docs are hand written and stay editable in development.
- In-code docstrings are the source of truth for what the code does.
- `uv run mkdocs build --strict` produces `site/`; output is build output.
- A decision change writes an ADR and updates the affected planning doc or
  diagram in the same activity.

---

## 8. Costs and anti-patterns

- `--fast` is the edit loop. Do not run `--story` after every edit.
- At most two story-level runs per story: one for evidence, one to confirm after
  approval.
- Do not run gates while an executor is editing.
- A false green is worse than a false red: a gate that is not configured says
  `[SKIP]`; it never pretends to have run.

---

## 9. Acceptance for this harness

- [ ] `--planning` is green on the foundation.
- [ ] `--activity` in planning exits non-zero with `[BLOCKED]`.
- [ ] `--start-dev` without `--user-approved` fails.
- [ ] `--schedule` prints parallel batches for independent activities.
- [ ] `--claim` rejects an activity outside the current batch.
- [ ] `--activity` fails when a file outside `touches` changed.
- [ ] `--story` exits `3` without approval.
- [ ] `--story` passes after `--approve-story`.
- [ ] The plugin denies source edits in planning.
- [ ] `uv run pytest -q scripts/test_harness_lib.py` is green in under 1 s.
