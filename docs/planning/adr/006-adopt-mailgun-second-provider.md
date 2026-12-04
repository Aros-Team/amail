# 006 — Adopt Mailgun as the second provider

- **Status:** accepted
- **Date:** 2026-12-04
- **Activity:** ACT-03 (US-001)
- **Deciders:** Jorge

## Context

US-003 made the core provider-neutral: routes reach inbound mail through
`EmailReceiver.handle`, providers self-register, health and settings live in the
provider package, and no route imports a provider SDK (ADR-005). Resend stayed
the default, but the architecture claimed a provider can be swapped by an
environment variable without touching routes or services — a claim only a second
provider can prove.

US-001 needs that provider to cover the same surface as Resend: outbound send
and inbound webhook with forwarding. The selection criteria were constrained by
the project's operating shape:

- a permanent free tier usable for a small self-hosted deployment;
- inbound routing (a webhook for received mail), not only outbound sending;
- signed inbound webhooks, so the receiver can reject spoofed requests;
- an HTTP API that fits `httpx` without adding another vendor SDK;
- a free plan that does not require a credit card to start.

## Decision

Adopt **Mailgun Free** as the optional second provider, selected with
`EMAIL_PROVIDER=mailgun`. Resend remains the default. The provider lives in
`src/amail/providers/mailgun/` and self-registers like any other provider, so no
route or service changes.

The integration uses Mailgun's HTTP API directly:

- **Outbound:** `POST {base_url}/v3/{domain}/messages` with HTTP Basic auth
  (`api` as the username, the API key as the password) and a form-encoded body.
  `base_url` is `https://api.mailgun.net` for `MAILGUN_REGION=us` and
  `https://api.eu.mailgun.net` for `eu`.
- **Inbound:** Mailgun posts an `application/x-www-form-urlencoded` body that
  carries `signature`, `timestamp` and `token`. The receiver verifies
  `HMAC-SHA256(signing_key, timestamp + token)` before processing and rejects
  timestamps older than 15 minutes (5 minutes of future skew is also rejected).
- **Settings:** `MAILGUN_API_KEY`, `MAILGUN_DOMAIN`,
  `MAILGUN_WEBHOOK_SIGNING_KEY` and `MAILGUN_REGION`, owned by
  `MailgunSettings`.

The free-plan envelope is part of the decision: 100 emails/day, one custom
sending domain, one inbound route and no credit card.

## Alternatives considered

| Alternative | Why not |
| --- | --- |
| Brevo | Inbound requires a dedicated inbound subdomain separate from the sending domain, and the webhook has no native request signature to verify. |
| MailerSend | Tighter free quota and less complete inbound documentation; the webhook story is weaker than Mailgun's signed form. |
| SendGrid | No permanent free plan; the free tier is time-limited, so a self-hosted default cannot rely on it. |
| Amazon SES | Cheap at volume, but inbound needs SNS topics plus S3 storage and IAM plumbing — more moving parts than a signed webhook. |
| Keep Resend only | Leaves the provider-neutral claim untested and gives no fallback if Resend's free tier changes. |

## Consequences

- **Positive:** the provider-neutral core is proven by a second implementation
  with no route or service change.
- **Positive:** Mailgun has a permanent free tier with inbound routes and signed
  webhooks, which matches Amail's stateless deployment.
- **Positive:** the outbound path uses `httpx` (already a transitive dependency)
  instead of a vendor SDK, keeping the provider small.
- **Negative:** the free plan caps sending at 100 emails/day and allows one
  custom domain and one inbound route; heavier use needs a paid plan.
- **Negative:** the inbound replay window is 15 minutes; a webhook delayed beyond
  that is rejected and the message is not forwarded.
- **Negative:** attachments are not forwarded; only `body-html` or `body-plain`
  reaches the forward targets.
- **Limitation:** both providers can authenticate the same domain for sending,
  but the inbound MX belongs to one provider. Receiving is single-provider per
  domain; failover is outbound-only.
- **Follow-up:** automatic failover between Resend and Mailgun was an open
  question here; it is resolved by ADR-007 (optional ordered outbound failover,
  off by default, inbound still single-provider).
- **Implemented:** ACT-01 added the sender and settings, ACT-02 the receiver, and
  ACT-03 this decision plus the provider guide and planning updates.

## References

- `docs/providers/mailgun.md` — operator setup guide.
- `docs/planning/contracts.md` — Mailgun send and inbound transport.
- `docs/planning/architecture.md` — external systems and provider list.
- `docs/planning/stack.md` — dependency and ADR row.
- Related ADRs: `003-provider-architecture.md` (registry and Protocols),
  `005-provider-owned-inbound-contract.md` (receiver owns transport).
