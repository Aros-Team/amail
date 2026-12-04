# Backlog

> User stories live here. Write them coarse: a want, the value behind it, and
> the acceptance bullets you already know. Open questions are expected.
>
> The orchestrator derives activities and tasks from a story **only after you
> pick it**. Do not pre-decompose the whole backlog.
>
> Status: `pending` | `active` | `awaiting-approval` | `done` | `dropped`
> Exactly one story may be `active` at a time.

---

## US-001 — Add a second provider with inbound webhook

- status: pending
- value: Amail stops depending on a single vendor: a second provider gives a
  fallback path and validates that the provider contract is real.
- acceptance:
  - `EMAIL_PROVIDER=<name>` sends single and batch email through the new
    provider with the configured domain.
  - The provider's inbound webhook is received on its own route, verified
    cryptographically, and rejected on invalid or replayed requests.
  - Accepted inbound messages are forwarded through the active provider's sender,
    reusing the routing contract.
  - Settings are env-driven and documented in `.env.example`.
  - Tests cover the sender, the signature verification and the forwarding path,
    with no network calls.
  - A provider guide, the contracts document and the webhook sequence are
    updated.
- open questions:
  - Which provider: Mailgun (100/day, one inbound route, HMAC) or another?
  - US or EU region?
  - Same domain for sending and inbound, or a dedicated subdomain?
  - Keep Resend as the default provider?
  - Attachments: forward, ignore, or out of scope?

---

## US-002 — Provider failover

- status: pending
- value: a provider outage stops degrading delivery silently; Amail can fall back
  or alert the operator.
- acceptance:
  - Failover behavior is explicit (automatic or operator-driven) and documented.
  - The trigger conditions are typed errors, not string matching.
  - A failed send never duplicates a successful one without an explicit reason.
  - Tests cover the chosen trigger and the non-trigger paths.
- open questions:
  - Automatic failover or a manual switch?
  - Retry budget and ordering between providers?
  - Should batch reports mention which provider handled each email?

---

## How to add a story

1. Append a `## US-00N — Title` section.
2. Fill `status`, `value`, `acceptance` and `open questions`.
3. Do not write activities or tasks here; that is the orchestrator's job.
