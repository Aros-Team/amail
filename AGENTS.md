# AGENTS.md — Amail

> Agent navigation map. Read only what you need (progressive disclosure).
> Two stages, one direction: **PLANNING → DEVELOPMENT**.

## Before start

1. `uv run python scripts/harness.py --stage` — prints the stage. Do not guess it.
2. Run the current stage checks:
   - `planning` → `uv run python scripts/harness.py --planning`
   - `development` → `uv run python scripts/harness.py --fast`
3. If anything is red, **STOP** and resolve the environment. A red environment
   is not a starting point.
4. Read `progress/current.md` and `BACKLOG.md`.
5. In `development`, read `activities.json` and run
   `uv run python scripts/harness.py --schedule`.

## Repo map

| Path | When read |
| --- | --- |
| `BACKLOG.md` | always; user stories |
| `.harness/state.json` | always; the current stage |
| `docs/planning/overview.md` | understand the product |
| `docs/planning/architecture.md` | before any design decision |
| `docs/planning/stack.md` | technology choices |
| `docs/planning/contracts.md` | before touching an interface |
| `docs/planning/structure.md` | before creating files/folders |
| `docs/planning/c4/*.puml` | system context, containers |
| `docs/planning/sequences/*.puml` | flows you are about to change |
| `docs/planning/adr/` | decisions already taken |
| `docs/harness/development.md` | stage and story workflow |
| `docs/harness/verification.md` | gates and commands |
| `docs/harness/testing.md` | before writing tests |
| `docs/harness/conventions.md` | before writing code |
| `docs/harness/structure.md` | where harness files live |
| `docs/harness/git-tracking.md` | tracked vs ignored |
| `activities.json` | the selected story's plan |
| `progress/current.md` | live session state |
| `progress/history.md` | past context |
| `scripts/harness.py` | verification engine |
| `scripts/harness_lib.py` | scheduling and backlog logic |
| `.opencode/agent/` | role definitions |
| `.opencode/plugins/` | protocol enforcement |

Product references:

| Path | When read |
| --- | --- |
| `src/amail/` | production code |
| `tests/` | test suite |
| `config/amail.example.yml` | routing contract shape |
| `docs/providers/` | provider setup guides |
| `docs/deploy/` | deployment guides |
| `.github/workflows/release.yml` | CI gates (not the harness) |

All paths are relative to the repo root. No absolute paths, no `../`.

## Stack

- **Python 3.11+, FastAPI, uv**
- Package manager: **uv** (`uv.lock`)
- Harness: `uv run python scripts/harness.py`
- Tests: `uv run pytest -q`
- Build: `uv build`
- Documentation generator: `uv run mkdocs build --strict`

## Hard rules

1. **The stage is exclusive and one-way.** PLANNING defines the foundation;
   DEVELOPMENT builds it. You cannot return to PLANNING. Planning artifacts stay
   editable in development.
2. **PLANNING touches no code and no tests.** No source edits, no test files, no
   build. The harness and the plugin block them.
3. **One story at a time.** Pick it from `BACKLOG.md`, set it to `active`, and
   derive activities for that story only.
4. **Activities are derived, never pre-generated.** If the user has not selected
   a story, there are no activities for it.
5. **Every activity starts with `DOCUMENT`.** Decisions go to an ADR and the
   affected planning doc/diagram; new public surface gets docstrings in the code.
6. **TDD applies to the story, not the repository.** The tests activity precedes
   the implementation activity.
7. **Parallel batches are mandatory.** If `--schedule` prints a batch of N
   activities, launch N `task-executor` subagents in ONE message.
8. **The user approves the story.** No agent can mark a story `done` on its own.
9. **State files are orchestrator-only.** Executors never write
   `activities.json`, `BACKLOG.md` or `progress/`.
10. **Document in `progress/current.md` while working**, not after.
11. **CI does not run the harness.** CI runs the gates directly; the harness is a
    local, agent-facing protocol.

## PLANNING

Allowed: `docs/planning/**`, `BACKLOG.md`, `AGENTS.md`, `.opencode/**`,
`scripts/**`, `progress/**`, tooling manifests (`pyproject.toml`, `uv.lock`,
`mkdocs.yml`) and `.env.example`.

Produce or refine:

- `docs/planning/overview.md` — what the product is, for whom, and what is out.
- `docs/planning/architecture.md` — C4 context/container narrative and layers.
- `docs/planning/stack.md` — technologies and why; one ADR per real decision.
- `docs/planning/structure.md` — where code will live.
- `docs/planning/contracts.md` — contracts between applications/services.
- `docs/planning/c4/context.puml`, `container.puml`, `component.puml`.
- `docs/planning/sequences/*.puml` — the flows that matter.
- `BACKLOG.md` — coarse user stories, in the user's words.

Planning is done when `uv run python scripts/harness.py --planning` is green **and** the
user says so. Then, and only then:

```bash
uv run python scripts/harness.py --start-dev --user-approved --by <name>
```

Never run `--start-dev` on your own initiative. Ask first.

## DEVELOPMENT

### 1. Select and plan the story

1. Take the story the user picks; set `- status: active` in `BACKLOG.md`.
2. Resolve its `open questions` with the user **before** decomposing.
3. Write the activities in `activities.json`:
   - `storyId` is the only link to the story.
   - `dependsOn` is the real technical order (`[]` = independent).
   - `touches` lists every path prefix the activity may write.
   - The first task of every activity is its documentation task.
4. Show the decomposition to the user. Wait for the OK. Nothing runs yet.
5. `uv run python scripts/harness.py --schedule` → batches.

### 2. Execute one batch

1. Read the first batch. If it has N activities, launch N executors **in one
   message**.
2. Each executor claims first: `uv run python scripts/harness.py --claim ACT-xx`.
   The plugin blocks edits until the whole batch is claimed.
3. Each executor runs its tasks in order: document, test, implement.
4. When an executor returns, verify: `uv run python scripts/harness.py --activity ACT-xx`.
   Verification is serial, never while another executor is still editing.
5. When `--activity` is green, commit that activity before the next
   `--schedule`. The `touches` check diffs against `HEAD`, so the commit is
   what closes the activity's boundary.
6. Mark the activity and its tasks `done`, then `--schedule` again.

### 3. Close the story

1. All activities done. `uv run python scripts/harness.py --story US-xxx`.
2. If it exits `3`, the gates are green but the user has not approved.
   Present the evidence and ask.
3. On approval: `--approve-story US-xxx --by <name>`, then `--story US-xxx`
   again.
4. Mark the story `done`, archive the evidence to `progress/history.md`, reset
   `activities.json` for the next story.

## Verification commands

| Command | Step | Cost |
| --- | --- | --- |
| `uv run python scripts/harness.py --fast` | iterate | seconds |
| `uv run python scripts/harness.py --changed` | iterate | changed files + tests |
| `uv run python scripts/harness.py --activity ACT-xx` | close | targeted + docsgen |
| `uv run python scripts/harness.py --story US-xxx` | close | full + build + docsgen |
| `uv run python scripts/harness.py --schedule` | plan | instant |
| `uv run python scripts/harness.py --explain` | inspect | instant |

Rules:

- Do not run `--story` after every edit. It is the closing gate.
- Do not edit while a gate runs.
- A batch is closed only when every activity in it is verified.
- A `3` exit from `--story` is not a failure; it is the user approval boundary.

## User approval protocol

- **Story plan**: show the derived activities and their `touches`; wait for OK.
- **Story close**: show the diff summary, the tests that prove the behavior,
  the ADRs written and the generated docs; wait for the verdict.
- If the user rejects, adjust and ask again. Never mark `done` in advance.
- Record the approval with `--approve-story` and in `progress/history.md`.

## Session close

1. `uv run python scripts/harness.py --story US-xxx` is green and approved.
2. Story `done` in `BACKLOG.md`; `activities.json` cleared for the next story.
3. Summary appended to `progress/history.md`; `current.md` reset.
4. No temp files, debug prints or context-less TODOs.
5. Ask the user which story to take next.

## Greeting

```text
| > Hello, I am the main orchestrator for Amail.
We are in the <stage> stage. There are X pending stories.
What would you like to do today?
```
