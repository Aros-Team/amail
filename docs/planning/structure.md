# Structure

> The physical shape of the repository. A new top-level folder is an
> architecture change, not a convenience. Reconstructed on 2026-12-04.

## 1. Tree

```text
.
├── AGENTS.md
├── BACKLOG.md
├── activities.json              (local, ignored)
├── .harness/state.json
├── config/
│   ├── amail.example.yml
│   └── amail.yml                (local, ignored)
├── docs/
│   ├── planning/                foundation, C4, sequences, ADR
│   ├── harness/                 how verification works
│   ├── providers/               provider setup guides
│   └── deploy/                  deployment guides
├── scripts/
│   ├── harness.py
│   ├── harness_lib.py
│   ├── test_harness_lib.py
│   └── build_harness.py
├── src/amail/
│   ├── main.py                  app factory, middleware, provider imports
│   ├── dependencies.py          API key and rate-limit dependencies
│   ├── config/                  Settings and routing contract
│   ├── contracts/               EmailSender, EmailReceiver Protocols
│   ├── models/                  Pydantic schemas and error bodies
│   ├── middleware/              rate limiter, body limit
│   ├── providers/               registry, base class, resend/, mock/
│   ├── routes/                  health.py, messages.py
│   ├── services/                email_service.py, batch_reporter.py
│   ├── exceptions.py
│   └── logging_config.py
├── tests/                       pytest suite
├── site/                        generated docs (ignored)
└── pyproject.toml, uv.lock, Dockerfile, mkdocs.yml
```

## 2. What lives where

| Folder | Holds | Does not hold |
| --- | --- | --- |
| `routes/` | HTTP surface and response models | provider SDK calls, business rules |
| `services/` | orchestration and reporting | HTTP concerns, raw SDK errors |
| `providers/<name>/` | sender, receiver, errors, provider class, registration | routes, services |
| `contracts/` | Protocols only | implementations |
| `models/` | Pydantic request/response and error bodies | runtime behavior |
| `config/` | env settings and routing loader | business logic |
| `middleware/` | ASGI middleware and rate limiter | request handlers |
| `tests/` | pytest tests mirroring module names | fixtures shared through `conftest.py` |
| `docs/planning/` | foundation, C4, sequences, ADR | feature specs |
| `docs/harness/` | verification, workflow, conventions | product architecture |

## 3. Naming

| Element | Convention | Example |
| --- | --- | --- |
| Module | snake_case | `email_service.py` |
| Package | snake_case | `providers/resend/` |
| Class | PascalCase | `ResendSender` |
| Function | snake_case | `send_with_retry` |
| Constant | UPPER_SNAKE_CASE | `MAX_BODY_BYTES` |
| Test | `tests/test_<module>.py` | `tests/test_routes.py` |

## 4. Dependency direction

```text
routes → services → providers → contracts
                 ↘ models, config
```

- No cycles.
- `contracts/` imports typing only.
- `providers/` never imports `routes/` or `services/`.
- Cross-provider imports are forbidden; shared behavior goes to a contract or a
  base class.

## 5. Generated documentation

- Path: `site/` (MkDocs output; ignored).
- Produced by: `uv run mkdocs build --strict`.
- Never edited by hand. The source of truth is the docstring in the code and the
  hand-written planning/harness pages.

## 6. Adding a file or folder

1. Update this document and `docs/planning/architecture.md` in the same activity.
2. Add the test in `tests/test_<module>.py`.
3. Implement in the documented home.
4. Run `uv run python scripts/harness.py --activity ACT-xx`.

If the file does not fit, the architecture is wrong, not the folder.

## 7. Forbidden

- Generated files inside `src/`.
- A second test tree next to `tests/`.
- A new top-level folder without a docs update.
- Secrets or environment files in the tree.
