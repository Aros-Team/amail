# Contracts

> The promises between Amail and its callers, and between Amail and its
> providers. A contract is shape, errors, authentication and versioning.

## 1. Contract inventory

| Contract | Producer | Consumer | Transport | Version |
| --- | --- | --- | --- | --- |
| Send API | Amail | Application code | HTTPS / JSON | v1 |
| Batch send API | Amail | Application code | HTTPS / JSON | v1 |
| Inbound webhook | Provider | Amail | HTTPS / raw body + transport headers | v1 |
| Health API | Amail | Platform probes, operators | HTTPS / JSON | v1 |
| Provider contract | Amail | Provider packages | Python Protocols | v1 |
| Routing contract | Operator | Amail | YAML (env or file) | v1 |

## 2. Send API

- **Request:** `POST /api/v1/send`, header `X-API-Key`.
  Body: `to` (one email or list), `subject`, `body`, optional `cc`, `bcc`,
  `reply_to`, `from_email`.
- **Response:** `EmailResponse` — `success`, `message`, optional `email_id`,
  `request_id`, `to`. The service returns `success=false` for provider failures;
  it does not raise for them.
- **Errors:** `401` invalid or missing API key, `422` validation,
  `429` rate limit with `Retry-After`, `500` unexpected.
- **Idempotency:** not guaranteed; a retried client request may send twice.
- **Auth:** API key compared in constant time. Empty key rejects every request.

## 3. Batch send API

- **Request:** `POST /api/v1/send/batch`, header `X-API-Key`.
  Body: `emails` (max 25 by default, `AMAIL_MAX_BATCH_SIZE`), `parallel`,
  `continue_on_error`.
- **Response:** `BatchReport` with per-email results and counts.
- **Behavior:** best-effort. When some sends fail and `ADMIN_EMAIL` is set, an
  HTML failure report is sent through the active sender.
- **Errors:** same as send, plus `413` for an oversized request body.

## 4. Inbound webhook

- **Producer:** any registered provider. **Consumer:**
  `POST /api/v1/receive/{provider}`; `POST /api/v1/receive` stays as an alias
  for the active provider.
- **Input:** the raw request body plus the provider's transport headers. Resend
  sends `svix-id`, `svix-timestamp` and `svix-signature`.
- **Verification:** the receiver owns it. `EmailReceiver.handle(raw_body,
  headers)` verifies and parses the transport; the core never imports a provider
  SDK. Resend verifies the Svix signature over the raw body with its webhook
  secret. Any verification or decode failure raises `WebhookVerificationError`,
  which the route maps to `400`.
- **Processing:** `handle` delegates the parsed payload to `receive(payload)`.
  Only `email.received` is handled. Accepted recipients come from the routing
  contract; content is fetched from the provider with bounded retry and
  forwarded through the provider's injected sender. Outcome: `forwarded`,
  `ignored` or `error`.
- **Provider settings:** the provider package owns its own settings. Resend
  reads `RESEND_API_KEY` and `RESEND_WEBHOOK_SECRET` through `ResendSettings`;
  core `Settings` keeps only generic fields and the `EMAIL_PROVIDER` selector.
- **Auth:** transport signature, not API key.

## 5. Health API

- `GET /health` — liveness, no credentials.
- `GET /health/provider` — delegates to the active provider's `check_health()`.
  Resend verifies its key through `Domains.list`; failures return `503` with a
  generic category (`auth_error`, `connection_error`, `api_error`, `unknown`)
  and never leak raw SDK text.
- `GET /health/webhook` — delegates to the active provider's `webhook_status()`
  and reports whether the provider's webhook secret and the routing contract are
  present (`configured`, `missing_secret` or `missing_routes`).

## 6. Provider contract

`EmailSender` and `EmailReceiver` are `typing.Protocol`s in
`src/amail/contracts/`.

```text
EmailSender.send(to, subject, html=None, text=None, options=None) -> dict
EmailSender.send_with_retry(..., max_attempts=3) -> dict
EmailReceiver.handle(raw_body: bytes, headers: Mapping[str, str]) -> dict
EmailReceiver.receive(payload: dict) -> dict
```

- `send` returns `{"id", "request_id"}`; failures raise typed `EmailError`
  subclasses from the provider.
- `send_with_retry` retries only retryable errors and preserves the request id.
- `handle` verifies the provider transport (signature, timestamp, decoding) and
  parses the raw body into the provider's payload. It raises
  `WebhookVerificationError` on a verification or decode failure; any other
  outcome is returned as a status dictionary.
- `receive` processes an already parsed payload. Providers split transport
  concerns (`handle`) from message processing (`receive`).
- A provider owns its settings module and reads only its own environment
  prefix; the core settings never hold provider credentials.
- A provider reports its own health: `check_health()` for connectivity and
  `webhook_status()` for inbound readiness. Routes delegate and remap the
  result to HTTP.
- A provider constructs its sender once and injects it into its receiver; the
  receiver must not build a second sender.
- A provider self-registers in `providers/<name>/__init__.py` and is selected by
  `EMAIL_PROVIDER`.
- Adding a provider must not change routes or services; it adds a package and an
  ADR when it changes a cross-cutting decision.

## 7. Routing contract

YAML with `domain`, `inbound` rules (`to` local part, `forwards`) and an optional
`fallback`. Sources in order: `AMAIL_ROUTES`, `AMAIL_ROUTES_FILE`,
`config/amail.yml`. The domain drives the default `noreply@<domain>` sender.

## 8. Compatibility rules

- Additive changes are allowed: new optional fields, new endpoints.
- Removing or renaming a field is breaking: new version plus an ADR.
- Consumers ignore unknown fields.
- A contract change updates this document, the OpenAPI output and the contract
  tests in the same activity.

## 9. Open questions

- Should the second provider expose the same inbound payload shape, or should
  the receiver normalize provider-specific payloads into one internal event?
- Do we version the webhook independently from the send API?
