# 007 — Outbound provider failover

- **Status:** accepted
- **Date:** 2026-12-04
- **Activity:** ACT-03 (US-002)
- **Deciders:** Jorge

## Context

Amail supports Resend and Mailgun (ADR-006). Until now the operator chose one
active provider with `EMAIL_PROVIDER`; moving to the other provider was a
configuration change plus a restart. A provider can stop sending at any moment:
a free tier runs out of credits, an API key is revoked or rotated, an account is
rate limited, or the API returns `5xx`. Every one of those turns into
`EmailResponse(success=False)` for the caller.

Inbound cannot compensate. The MX records for a domain resolve to one provider,
so receiving is single-provider per domain (ADR-005, `docs/planning/overview.md`).
Failover therefore only makes sense for outbound sends, where either provider can
deliver the same message.

The open question in `overview.md` and `stack.md` was whether outbound failover
should be automatic or an operator action.

## Decision

Make failover **optional and ordered**, configured with
`EMAIL_FALLBACK_PROVIDERS` as a comma-separated list of provider names:

- `EMAIL_PROVIDER` is always the primary.
- `EMAIL_FALLBACK_PROVIDERS` names the providers to try, in order, after the
  primary. Entries are trimmed, empty entries are dropped and duplicates are
  removed while preserving order. The primary is excluded even if it is repeated
  in the list.
- An empty value (the default) keeps the current behavior: the active provider's
  sender, no composite.
- An unknown provider name is a configuration error. `get_provider` raises
  `ValueError`; Amail does not silently ignore a typo.

`providers.get_sender()` builds a `FailoverSender` when fallbacks are configured;
the service wires it once and the routes do not change.

### Failover triggers

A failure moves the send to the next provider when another provider can
plausibly solve it:

| Trigger | Signal |
| --- | --- |
| Quota exhausted | HTTP `402`, or `403` whose message contains `quota`, `credit` or `limit` (`quota_exceeded`) |
| Authentication | HTTP `401`/`403` (`authentication_error` when reported) |
| Rate limit | HTTP `429` (`rate_limit`) |
| Connection failure | transport timeout, DNS or connect error (`connection_error`) |
| Server failure | HTTP `5xx` (`server_error`) |

Payload validation (`validation_error`) and unknown or client errors do not fail
over. A fallback must never hide a rejected payload or duplicate a send that the
primary refused for a reason the next provider cannot fix.

### Retry budget

The primary keeps its own retry budget (`max_attempts`, 3 by default). Each
fallback gets **one** attempt (`max_attempts=1`), so retries are not multiplied
across providers and a quota-exhausted fallback does not spend three attempts
proving it. If every provider fails, the last error is raised unchanged and the
service turns it into `EmailResponse(success=False)`, as before.

### Result and observability

The winning provider is part of the result:

- `FailoverSender` adds a `provider` key to the provider's result dictionary.
- `EmailResponse.provider` carries it on single sends, and batch results carry it
  per email (the failure report also shows it).
- `provider` is `null` when the sender does not report one, such as a plain
  provider without failover (Resend and Mailgun add the key only through the
  composite).
- Each hop logs `email_failover` with `request_id`, `from_provider`,
  `to_provider`, `error_type` and `status_code`.

The `EmailSender` protocol has no `request_id` parameter, so each provider
generates its own id; the failover layer logs one correlation id for the whole
send without widening the contract.

## Alternatives considered

| Alternative | Why not |
| --- | --- |
| Manual provider switch | The operator must notice the outage and restart; a quota burn at night fails sends until the next deploy. It stays possible (leave `EMAIL_FALLBACK_PROVIDERS` empty) but is not the only way. |
| Round-robin across providers | Splits volume and reputation across providers, makes failures intermittent instead of ordered, and gives no clear primary for a stable sending domain. It also sends some mail through a provider the operator did not choose as default. |
| Always-on failover | Requires at least two configured providers and credentials, which breaks the single-provider deployment and the Mock/test setup. Failover should cost nothing to users who do not opt in. |
| Retry the same provider until quota recovers | Quota exhaustion is durable for the day; retrying burns the request budget and delays the failure instead of using the second provider. |

## Consequences

- **Positive:** a quota, auth, rate-limit, connection or `5xx` failure on the
  primary is transparently retried on the fallback; the caller gets a success
  with `provider` naming who sent it.
- **Positive:** opt-in and ordered, so the default single-provider behavior and
  the provider-neutral core are unchanged.
- **Negative — duplicate risk:** an ambiguous failure is indistinguishable from a
  rejected send. A timeout or `5xx` after the provider accepted the message can
  deliver the same email twice when the fallback succeeds. Failover trades at
  most-once for at-least-once on those paths; callers that cannot tolerate a
  duplicate should not configure fallbacks.
- **Negative — fallback quota:** failover does not create capacity. If both
  providers share the same exhausted quota or the fallback's free tier is also
  spent, the send still fails, now after spending the fallback attempt.
- **Negative — configuration error:** an unknown name in
  `EMAIL_FALLBACK_PROVIDERS` raises at sender construction; the deployment fails
  fast instead of sending through the primary only.
- **Limitation:** failover is outbound only. Inbound stays single-provider per
  domain because MX resolves to one host; a second provider can only receive on a
  different name or subdomain.
- **Implemented:** ACT-01 added the composite and `should_failover`, ACT-02 wired
  the service and exposed `EmailResponse.provider`, ACT-03 this decision and the
  documentation.

## References

- `docs/planning/contracts.md` — sender contract, `provider` field, inbound rule.
- `docs/planning/sequences/send.puml` — happy path plus the failover branch.
- `docs/planning/overview.md` — resolved open question and non-goals.
- `docs/providers/resend.md`, `docs/providers/mailgun.md` — operator setup.
- Related ADRs: `003-provider-architecture.md` (registry and Protocols),
  `005-provider-owned-inbound-contract.md` (receiver owns transport),
  `006-adopt-mailgun-second-provider.md` (the second provider).
