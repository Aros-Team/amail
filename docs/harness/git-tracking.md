# Git tracking contract

> What belongs in git and what stays local. This is part of the harness contract:
> a clean repository is a gate, not a preference.

## Track

| Path / kind | Why |
| --- | --- |
| `BACKLOG.md` | User stories; they are the product's memory |
| `.harness/state.json` | The stage is a project decision, shared by every clone |
| `docs/planning/**` | Overview, architecture, stack, contracts, C4, sequences, ADRs |
| `docs/harness/**` | How verification works |
| `docs/providers/**`, `docs/deploy/**` | Product setup and deployment guides |
| `AGENTS.md` | The agent entry point |
| `opencode.json` | Shared permissions and safety denies |
| `.opencode/agent/*.md` | Orchestrator and executor roles |
| `.opencode/plugins/harness-guard.js` | Protocol enforcement |
| `scripts/harness.py`, `harness_lib.py`, `test_harness_lib.py`, `build_harness.py` | The executable harness |
| `src/amail/`, `tests/`, `config/amail.example.yml` | The product |
| `pyproject.toml`, `uv.lock` | Reproducible installs |
| `mkdocs.yml`, Ruff config, Dockerfile, CI | The gates depend on them |
| `.gitignore` | The ignore policy |
| `progress/history.md` | Durable session record |
| `progress/explore/.gitkeep` | Keeps the research folder |
| `.env.example` (no secrets) | Documents required configuration |

## Do not track (local only)

| Path / kind | Why |
| --- | --- |
| `activities.json` | Execution state of one story; regenerated per story and prone to conflicts |
| `.harness/schedule.json` | Computed on every `--schedule` |
| `.harness/claims/**` | Live executor claims |
| `.harness/approvals.json` | Local approval cache; the durable proof is in `progress/history.md` |
| `progress/current.md` | Live session state |
| `site/`, `docs/site/`, `build/` | Generated documentation and build output |
| `.venv/`, `node_modules/` | Reproducible from the lockfile |
| `dist/`, `*.egg-info/` | Build output |
| `__pycache__/`, `.ruff_cache/`, `.pytest_cache/` | Caches |
| `.env`, `config/amail.yml`, keys, credentials | Secrets and local config |
| `*.log`, `*.tmp`, `.DS_Store` | Local noise |

## The stage record is tracked on purpose

`activities.json` and `progress/current.md` are local because they change
constantly and belong to one working session. `.harness/state.json` is different:
`planning → development` is a decision the whole project shares. Tracking it
means a fresh clone knows it cannot re-enter planning. Do not ignore it.

## Verify the policy

```bash
git status --short
git status --ignored --short | head -40
git check-ignore -v activities.json .harness/schedule.json progress/current.md
git ls-files .harness/ docs/planning/ progress/
```

Expected: `.harness/state.json`, `docs/planning/**`, `BACKLOG.md` and
`progress/history.md` are tracked; `activities.json`, the schedule, claims,
approvals and `current.md` are ignored; no secrets in `git status`.

## Rules

1. Never commit a secret, token, private key or credential file.
2. Never commit generated documentation or build output.
3. Commit one lockfile (`uv.lock`); do not add a second package manager lock.
4. `progress/history.md` is append-only.
5. A story closes only with the user's approval recorded in `history.md`.
6. If the tracking policy changes, update this file and `.gitignore` together.
