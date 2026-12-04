# Contracts

> The promises between Amail and its callers, and between Amail and its
> providers. A contract is shape, errors, authentication and versioning.

## 1. Contract inventory

| Contract | Producer | Consumer | Transport | Version |
| --- | --- | --- | --- | --- |
| Send API | Amail | Application code | HTTPS / JSON | v1 |
| Batch send API | Amail | Application code | HTTPS / JSON | v1 |
| Inbound webhook | Resend | Amail | HTTPS / form + Svix headers | v1 |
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

- **Producer:** Resend. **Consumer:** `POST /api/v1/receive`.
- **Input:** raw body plus `svix-id`, `svix-timestamp`, `svix-signature`.
- **Verification:** Svix signature over the raw body with
  `RESEND_WEBHOOK_SECRET`; any failure returns `400`.
- **Processing:** only `email.received` is handled. Accepted recipients come from
  the routing contract; content is fetched from Resend with bounded retry and
  forwarded to the resolved targets. Outcome: `forwarded`, `ignored` or `error`.
- **Auth:** signature, not API key.

## 5. Health API

- `GET /health` — liveness, no credentials.
- `GET /health/provider` — verifies the provider key through `Domains.list`;
  `503` with a generic category (`auth_error`, `connection_error`, `api_error`,
  `unknown`) and never leaks raw SDK text.
- `GET /health/webhook` — reports whether the webhook secret and routing contract
  are present.

## 6. Provider contract

`EmailSender` and `EmailReceiver` are `typing.Protocol`s in
`src/amail/contracts/`.

```text
EmailSender.send(to, subject, html=None, text=None, options=None) -> dict
EmailSender.send_with_retry(..., max_attempts=3) -> dict
EmailReceiver.receive(payload: dict) -> dict
```

- `send` returns `{"id", "request_id"}`; failures raise typed `EmailError`
  subclasses from the provider.
- `send_with_retry` retries only retryable errors and preserves the request id.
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
