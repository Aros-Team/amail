# Contracts

> The promises between Amail and its callers, and between Amail and its
> providers. A contract is shape, errors, authentication and versioning.

## 1. Contract inventory

| Contract | Producer | Consumer | Transport | Version |
| --- | --- | --- | --- | --- |
| Send API | Amail | Application code | HTTPS / JSON | v1 |
| Batch send API | Amail | Application code | HTTPS / JSON | v1 |
| Inbound webhook | Provider | Amail | HTTPS / raw body + transport headers | v1 |
| Mailgun send API | Amail | Mailgun | HTTPS / form-encoded | v3 |
| Mailgun inbound webhook | Mailgun | Amail | HTTPS / form-encoded | v1 |
| Health API | Amail | Platform probes, operators | HTTPS / JSON | v1 |
| Provider contract | Amail | Provider packages | Python Protocols | v1 |
| Routing contract | Operator | Amail | YAML (env or file) | v1 |

## 2. Send API

- **Request:** `POST /api/v1/send`, header `X-API-Key`.
  Body: `to` (one email or list), `subject`, `body`, optional `cc`, `bcc`,
  `reply_to`, `from_email`.
- **Response:** `EmailResponse` — `success`, `message`, optional `email_id`,
  `request_id`, `to`, `provider`. `provider` names the sender that handled the
  send when failover is configured; it is `null` for a plain provider without a
  failover composite. The service returns `success=false` for provider failures;
  it does not raise for them.
- **Errors:** `401` invalid or missing API key, `422` validation,
  `429` rate limit with `Retry-After`, `500` unexpected.
- **Idempotency:** not guaranteed; a retried client request may send twice.
- **Auth:** API key compared in constant time. Empty key rejects every request.

## 3. Batch send API

- **Request:** `POST /api/v1/send/batch`, header `X-API-Key`.
  Body: `emails` (max 25 by default, `AMAIL_MAX_BATCH_SIZE`), `parallel`,
  `continue_on_error`.
- **Response:** `BatchReport` with per-email results and counts. Each entry is an
  `EmailResponse` and carries the same `provider` field as a single send.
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
- **Single provider per domain:** MX records resolve to one provider, so
  receiving is not load-balanced or failed over. Two providers may share the
  same domain for sending (one SPF record including both and one DKIM selector
  each), but only one owns the inbound MX for a name. Use subdomains for
  separate inbound paths.
- **No inbound failover:** `EMAIL_FALLBACK_PROVIDERS` is an outbound-only
  setting. The receive route always uses the active provider's receiver; if that
  provider is down, inbound mail is not delivered by a fallback.

## 5. Mailgun provider transport

Mailgun is the optional second provider (`EMAIL_PROVIDER=mailgun`). It speaks a
different transport from Resend, but the core contract is unchanged: the route
calls `handle(raw_body, headers)` and the sender returns `{"id", "request_id"}`.
The decision is ADR-006.

### Outbound send

- **Endpoint:** `POST {base_url}/v3/{domain}/messages`.
- **Base URL:** `https://api.mailgun.net` for `MAILGUN_REGION=us` and
  `https://api.eu.mailgun.net` for `eu`; any other value falls back to US.
- **Auth:** HTTP Basic with `api` as the username and `MAILGUN_API_KEY` as the
  password.
- **Body:** `application/x-www-form-urlencoded` with `from`, `to` (repeated for
  multiple recipients), `subject`, `text`, `html`, `cc`, `bcc` and
  `h:Reply-To`. `MAILGUN_DOMAIN` fills the `{domain}` path segment.
- **Response:** `200` with a JSON `id`; the sender returns it under `id` and the
  service surfaces it as `email_id`.
- **Sender default:** `noreply@<routing domain>` unless `from_email` is set.

### Inbound webhook

- **Transport:** `application/x-www-form-urlencoded`, not JSON. The route still
  passes the untouched raw body to `handle`.
- **Fields used by the receiver:**

  | Field | Use |
  | --- | --- |
  | `signature` | Hex HMAC-SHA256 digest to verify |
  | `timestamp` | Unix time used in the signed message and the replay check |
  | `token` | Random per-delivery token used in the signed message |
  | `from` | Envelope sender, shown in the forwarded subject |
  | `recipient` | Address resolved against the routing contract |
  | `subject` | Original subject, prefixed with `FWD:` |
  | `body-html` | HTML body forwarded when present |
  | `body-plain` | Plain-text body forwarded when no HTML body exists |

- **Verification:** `HMAC-SHA256(MAILGUN_WEBHOOK_SIGNING_KEY, timestamp + token)`
  compared in constant time. The receiver rejects missing `signature`,
  `timestamp` or `token` fields, an empty signing key, a mismatched digest, a
  timestamp older than 15 minutes, and a timestamp more than 5 minutes in the
  future. Every rejection raises `WebhookVerificationError`; the route maps it
  to `400`.
- **Processing:** `receive(payload)` resolves `recipient` through the routing
  contract and forwards `body-html` (or `body-plain`) to the targets through the
  injected sender. No targets means `ignored`; a missing routing config means
  `error`.
- **Attachments:** not part of the contract; only the body is forwarded.

### Error mapping

| Mailgun response | Raised error | `error_type` | Retried by `send_with_retry` |
| --- | --- | --- | --- |
| `401`, `403` | `MailgunAPIError` | `authentication_error` | no |
| `400` | `MailgunAPIError` | `validation_error` | no |
| `429` | `MailgunRateLimitError` | `rate_limit` (`reset_at` from `Retry-After`) | yes |
| `5xx` | `MailgunServerError` | `server_error` | yes |
| other `4xx` | `MailgunAPIError` | `client_error` | no |
| transport failure | `MailgunConnectionError` | `connection_error` | yes |

All errors derive from `MailgunError`, which derives from `EmailError`, so the
routes translate them like any other provider failure. Retries use exponential
backoff with a maximum of 3 attempts by default.

## 6. Health API

- `GET /health` — liveness, no credentials.
- `GET /health/provider` — delegates to the active provider's `check_health()`.
  Resend verifies its key through `Domains.list`; failures return `503` with a
  generic category (`auth_error`, `connection_error`, `api_error`, `unknown`)
  and never leak raw SDK text.
- `GET /health/webhook` — delegates to the active provider's `webhook_status()`
  and reports whether the provider's webhook secret and the routing contract are
  present (`configured`, `missing_secret` or `missing_routes`).

## 7. Provider contract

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

### Outbound failover (optional)

`EMAIL_FALLBACK_PROVIDERS` is a comma-separated, ordered list of provider names.
`EMAIL_PROVIDER` is the primary; the listed providers are tried in order after
it. Empty (the default) means no failover: `get_sender()` returns the active
provider's sender. A configured list makes `get_sender()` return a
`FailoverSender` composite. Entries are trimmed, empty values dropped, duplicates
removed and the primary excluded; an unknown name raises `ValueError` from
`get_provider` at construction, a configuration error rather than a silent skip.

- **Failover triggers:** quota (`402`, or `403` with `quota`, `credit` or
  `limit` in the message, `quota_exceeded`), authentication (`401`/`403`), rate
  limit (`429`, `rate_limit`), connection errors (`connection_error`) and `5xx`
  (`server_error`).
- **No failover:** validation (`validation_error`), other client errors and
  unknown errors are raised immediately on the primary.
- **Retry budget:** the primary uses `max_attempts` (3 by default); each fallback
  gets one attempt (`max_attempts=1`). When every provider fails, the last error
  is raised unchanged.
- **Result:** the winning result gains a `provider` key naming who sent it; the
  service maps it to `EmailResponse.provider` and the batch results keep it per
  email.
- **Duplicates:** a timeout or `5xx` after the provider accepted the message is
  ambiguous, so the fallback can deliver a second copy. Failover is
  at-least-once on those paths; callers that cannot tolerate duplicates leave
  `EMAIL_FALLBACK_PROVIDERS` empty.
- **Inbound:** never fails over. See section 4.

The decision is ADR-007.

## 8. Routing contract

YAML with `domain`, `inbound` rules (`to` local part, `forwards`) and an optional
`fallback`. Sources in order: `AMAIL_ROUTES`, `AMAIL_ROUTES_FILE`,
`config/amail.yml`. The domain drives the default `noreply@<domain>` sender.

## 9. Compatibility rules

- Additive changes are allowed: new optional fields, new endpoints.
- Removing or renaming a field is breaking: new version plus an ADR.
- Consumers ignore unknown fields.
- A contract change updates this document, the OpenAPI output and the contract
  tests in the same activity.

## 10. Open questions

- Should the second provider expose the same inbound payload shape, or should
  the receiver normalize provider-specific payloads into one internal event?
- Do we version the webhook independently from the send API?
