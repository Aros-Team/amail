# Stack

> What Amail is built with, and why. Changing the stack is an ADR.

## 1. Runtime and language

- **Language:** Python 3.11+ — the lower bound in `pyproject.toml`; the local
  virtualenv uses 3.13.
- **Runtime version:** pinned in `.python-version` (3.13) and CI
  (`.github/workflows/release.yml`).
- **Style:** Ruff formatter (88 columns), Ruff linter with `E`, `W`, `F`, `I`,
  `UP`, `B`, `C4`, `SIM`, `N`, `RET`, `RUF`, `ANN`, `D`; zero warnings.
- **Static types:** `ty` 1.1.0, analysis target 3.11.

## 2. Frameworks and libraries

| Concern | Choice | Why | ADR |
| --- | --- | --- | --- |
| Web/API | FastAPI 0.141 | OpenAPI, validation, dependency injection | — |
| ASGI stack | Starlette 1.1, uvicorn 0.30 | Middleware and server | — |
| Validation | Pydantic 2.9 + pydantic-settings | Env settings and schemas | — |
| Email provider | Resend SDK 2.23 | Default delivery and inbound webhook | ADR-003 |
| Second provider | Mailgun HTTP API via httpx 0.27 | Permanent free tier with inbound routes and signed webhooks, no vendor SDK | ADR-006 |
| Retries | tenacity 8.3 | Exponential backoff with a shared request id | — |
| Logging | structlog 24.4 | Structured events | — |
| Routing contract | PyYAML 6 | Declarative inbound rules | ADR-002 |
| Rate limiting | In-house sliding window | Defense in depth without shared state | ADR-001 |

Rule: a new runtime dependency needs a reason and a lockfile update. A new
foundational dependency needs an ADR.

## 3. Data

- **Primary store:** none. The service is stateless by design.
- **Migrations:** none.
- **Cache/queue:** none. Rate-limit state is process-local.

## 4. Tooling

| Purpose | Tool |
| --- | --- |
| Package manager | uv (`uv.lock`) |
| Tests | pytest 8.3 + pytest-asyncio |
| Lint and format | Ruff 0.6 |
| Types | ty 1.1 |
| Documentation | MkDocs 1.6 + mkdocstrings (API reference from docstrings) |
| Build | hatchling via `uv build` |
| CI | GitHub Actions (`release.yml`, release-please) |
| Container | Docker, `ghcr.io/aros-team/amail` |

The documentation generator is mandatory in the harness: it turns docstrings into
the readable API reference. Generated output (`site/`) is build output.

## 5. Environments

| Environment | Purpose | Data |
| --- | --- | --- |
| local | development, Mock provider | fixtures, no network |
| production | Cloud Run or container host | real recipients, secrets from env |

## 6. Hosting and operations

Amail runs as a container: Cloud Run by default, Docker or any container host
otherwise. Cloud Run dictates the operational shape:

- HTTP-only ingress; no arbitrary TCP ports.
- One worker per instance; the platform scales instances.
- Secrets from the platform secret manager, injected as env vars.
- Health endpoints back the platform probes.

Configuration is environment-based; secrets never live in the repository. The
Dockerfile reads `AMAIL_WORKERS` for self-hosted deployments.

Delivery settings: `EMAIL_PROVIDER` selects the active provider. The optional
`EMAIL_FALLBACK_PROVIDERS` is a comma-separated, ordered list of providers tried
after the primary when an outbound send hits a failover-eligible error; empty
keeps the single-provider path (ADR-007). Inbound never fails over: the receive
route always uses the active provider's receiver.

## 7. Deliberate omissions

- **Database or ORM** — nothing to persist; configuration and routing are enough.
- **Template engine** — removed in favor of plain text and code-built HTML.
- **Mail server (SMTP listener)** — Cloud Run cannot expose port 25 and
  deliverability is a provider concern.
- **Background worker** — sends are synchronous with bounded retries.

## 8. Pending decisions

- None. Outbound failover was decided on 2026-12-04 (ADR-007): optional and off by
  default, enabled by the ordered `EMAIL_FALLBACK_PROVIDERS` list; inbound stays
  single-provider per domain.
