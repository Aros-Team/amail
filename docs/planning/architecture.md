# Architecture

> The shape of Amail: context, containers, components and the rules that hold
> them together. Reconstructed from the code on 2026-12-04.

## 1. System context

Amail is an HTTP email service. Applications send email to it; inbound email
arrives from the provider as a signed webhook; accepted messages are forwarded
through the same sending path. It depends on an external email provider for
delivery and inbound events — Resend by default, Mailgun as an optional second
provider — and on a declarative YAML routing contract for addresses and targets.

Diagram: `docs/planning/c4/context.puml`.

| External system | Purpose | Failure behavior |
| --- | --- | --- |
| Resend API | Outbound delivery, inbound content fetch | Send returns `EmailResponse(success=False)`; health reports unhealthy |
| Resend webhook | Inbound `email.received` events | Rejected with 400 when the signature does not verify |
| Mailgun API | Optional outbound delivery (ADR-006) | Provider raises typed `MailgunError`; the service returns `EmailResponse(success=False)` |
| Mailgun webhook | Optional inbound route events | Rejected with 400 when the HMAC or timestamp does not verify |
| Platform secret manager | API keys, webhook secret, routing YAML | Startup fails in production when the API key is missing |

**Sending versus receiving.** Two providers may authenticate the same domain for
outbound sending: one SPF record includes both and each provider publishes its
own DKIM selector. Receiving is different. The MX records for a name resolve to
one provider, so inbound is single-provider per domain and failover does not
apply to it. Separate inbound paths need subdomains.

## 2. Containers

Diagram: `docs/planning/c4/container.puml`.

| Container | Technology | Responsibility |
| --- | --- | --- |
| Amail API | Python 3.11+, FastAPI, uvicorn | HTTP surface, validation, provider orchestration |
| Amail container image | Docker, Cloud Run or any container host | Runtime unit; one process, configurable workers |
| Resend | External SaaS | SMTP delivery, inbound reception, message storage for fetch |
| Mailgun | External SaaS (optional) | Outbound delivery, inbound routes, signed form webhooks |
| Routing file / secret | YAML (`AMAIL_ROUTES`, `AMAIL_ROUTES_FILE`, `config/amail.yml`) | Domain, accepted recipients, forward targets, fallback |

Rules:

- Amail owns no data store. State is request-scoped plus a process-local rate
  limiter.
- Every external call has a timeout and a documented failure mode.
- Cross-boundary contracts live in `docs/planning/contracts.md`.

## 3. Components

Diagram: `docs/planning/c4/component.puml`.

Dependencies flow one way: **routes → services → providers → contracts**.

| Layer | Contains | May import from |
| --- | --- | --- |
| `routes/` | `health`, `messages` | services, providers (registry), models, config, middleware |
| `services/` | `EmailService`, batch reporter | providers, models, config |
| `providers/` | `resend`, `mailgun`, `mock`, registry, base class, provider settings | contracts, config, exceptions, pydantic-settings |
| `contracts/` | `EmailSender`, `EmailReceiver` Protocols | typing only |
| `models/` | Pydantic schemas, error bodies | pydantic |
| `config/` | `Settings`, routing contract loader | pydantic-settings, yaml |
| `middleware/` | rate limiter, body-limit middleware | starlette |
| `dependencies.py` | API key and rate-limit dependencies | fastapi, middleware |

Rules:

- No cycles between layers.
- Routes never import or call a provider SDK. Inbound transport work (signature
  verification, timestamp checks, payload decoding) belongs to the provider
  receiver, which the route reaches only through `receiver.handle(raw_body,
  headers)`.
- The provider owns inbound transport: it receives the untouched raw body and
  the transport headers, verifies its own signing scheme and parses its own
  payload before processing.
- Provider settings live in the provider package (for example `ResendSettings`
  reading `RESEND_*`, `MailgunSettings` reading `MAILGUN_*`); core `Settings`
  keeps only generic fields.
- Health and webhook reporting delegate to the active provider through
  `check_health()` and `webhook_status()`; the routes do not read provider keys.
- Providers never import routes or services. The receiver receives its sender by
  injection, not by constructing one.
- A new layer or a new top-level package needs an ADR.

## 4. Data

- No database, no object storage, no queue.
- Environment settings are validated by a cached Pydantic `Settings`.
- The routing contract is loaded and validated once per process.
- Rate limiting is in-memory and per instance; it is defense in depth, not a
  shared quota. See ADR-001.

## 5. Cross-cutting concerns

- **Configuration**: core `Settings` for generic env vars; each provider package
  owns its own settings; the routing contract holds domain and rules. No
  scattered `os.getenv`.
- **Secrets**: API keys and webhook secrets come from env or the platform secret
  manager; never from the image.
- **Logging**: structlog event name first, `request_id` on send paths,
  `duration_ms` for external calls, no secrets or full bodies.
- **Errors**: hierarchy rooted at `EmailError`; providers map SDK failures to
  retryable and non-retryable types; routes translate to HTTP.
- **Delivery**: outbound sends go through `get_sender()`, which wraps the active
  provider and the ordered `EMAIL_FALLBACK_PROVIDERS` in a `FailoverSender` when
  fallbacks are configured. Inbound always uses the active provider's receiver;
  there is no inbound failover (ADR-007).
- **Authentication**: `X-API-Key` on send endpoints, constant-time comparison;
  the webhook uses the provider transport signature and no API key (Resend:
  Svix; Mailgun: HMAC-SHA256 over `timestamp + token`).
- **Rate limits**: per-group sliding window in memory; overrides via
  `AMAIL_RATE_LIMIT_*`.
- **Health**: `/health`, `/health/provider`, `/health/webhook`; public and
  credential-tolerant. The provider checks delegate to the active provider:
  `check_health()` probes connectivity and `webhook_status()` reports the
  webhook secret and routing readiness.

## 6. Decisions

Decisions live in `docs/planning/adr/`. This document describes the current
state; ADRs record why it changed. A story that changes the architecture updates
this document and adds an ADR in the same activity.
