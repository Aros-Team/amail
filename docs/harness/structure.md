# Harness Structure

> Where every harness file lives, what belongs in each folder, and how to add one.

---

## 1. Tree

```text
.
├── AGENTS.md
├── BACKLOG.md
├── activities.json                 (local)
├── opencode.json
├── mkdocs.yml
├── .harness/
│   ├── state.json                  (tracked)
│   ├── schedule.json               (local)
│   ├── claims/                     (local)
│   └── approvals.json              (local)
├── .opencode/
│   ├── agent/main-orchestrator.md
│   ├── agent/task-executor.md
│   └── plugins/harness-guard.js
├── docs/
│   ├── planning/                   foundation, C4, sequences, ADR
│   ├── harness/                    how verification works
│   ├── providers/                  provider guides
│   └── deploy/                     deployment guides
├── progress/
│   ├── current.md                  (local)
│   ├── history.md                  (tracked)
│   └── explore/                    research notes
├── scripts/
│   ├── harness.py
│   ├── harness_lib.py
│   ├── test_harness_lib.py
│   └── build_harness.py
├── site/                           generated docs (ignored)
└── src/amail/, tests/              product code
```

| Path | Holds |
| --- | --- |
| `AGENTS.md` | Entry point and contract |
| `BACKLOG.md` | User stories |
| `activities.json` | Activities of the active story (local) |
| `.harness/state.json` | Stage (tracked) |
| `.harness/schedule.json` | Computed batches (local) |
| `.harness/claims/` | Active executor claims (local) |
| `.harness/approvals.json` | Recorded user approvals (local) |
| `.opencode/agent/` | Orchestrator and executor roles |
| `.opencode/plugins/` | `harness-guard.js` protocol enforcement |
| `docs/planning/` | Foundation: overview, architecture, stack, contracts, C4, ADR |
| `docs/harness/` | How verification works |
| `docs/harness/activities.schema.json` | JSON Schema for `activities.json` |
| `scripts/harness.py` | Engine |
| `scripts/harness_lib.py` | Pure scheduling/backlog logic |
| `scripts/test_harness_lib.py` | Engine logic tests |
| `scripts/build_harness.py` | Bootstrap of local state |
| `progress/current.md` | Live session (local) |
| `progress/history.md` | Durable record (tracked) |
| `site/` | Generated documentation site (build output) |

`src/amail/` is product code, documented in `docs/planning/structure.md`.

---

## 2. Dependency direction

```text
BACKLOG.md  ->  activities.json  ->  schedule  ->  executors  ->  gates
```

- `BACKLOG.md` is user-owned.
- `activities.json` is derived from one story and is orchestrator-owned.
- The schedule is computed, never hand written.
- Executors only write inside their `touches`.
- Gates prove the result.

---

## 3. Adding a file

| File kind | Home | Rule |
| --- | --- | --- |
| Harness command | `scripts/harness.py` | Add the flag to `printHelp` and the tests |
| Pure logic | `scripts/harness_lib.py` | Unit test in the spec file first |
| Orchestrator behaviour | `.opencode/agent/main-orchestrator.md` | Keep state ownership rules |
| Executor behaviour | `.opencode/agent/task-executor.md` | Keep the document/test/implement loop |
| Planning artifact | `docs/planning/` | Update `BACKLOG.md`? No: stories only |
| Decision | `docs/planning/adr/` | One decision, indexed |

If a file does not fit, the structure is wrong, not the folder.

---

## 4. Forbidden

- A hand-written feature spec next to the code (docstrings are the source).
- Generated docs edited by hand or committed.
- State files written by an executor.
- A second harness entry point (the old `scripts/harness.py` is removed).
- A batch executed serially.
- A story closed without recorded approval.

---

## 5. Definition of done

- [ ] The file lives in its documented home.
- [ ] The engine change has a unit test.
- [ ] The docs that describe the tree are still true.
- [ ] `uv run pytest -q scripts/test_harness_lib.py` is green.
