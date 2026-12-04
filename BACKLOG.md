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

- status: done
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

## US-002 — Outbound provider failover

- status: pending
- value: a provider outage stops degrading outbound delivery silently. Failover
  covers sending only; inbound stays with one provider per domain because MX
  records cannot be split reliably.
- acceptance:
  - Failover behavior is explicit (automatic or operator-driven) and documented.
  - Only outbound sends fail over; inbound routes and receivers are never
    switched by this feature.
  - The trigger conditions are typed errors, not string matching.
  - A failed send never duplicates a successful one without an explicit reason.
  - The provider that handled each send is visible in logs and, when relevant, in
    the batch report.
  - Tests cover the chosen trigger, the non-trigger paths and the no-duplicate
    guarantee.
  - The inbound single-provider constraint is documented in the planning docs
    and the provider guides.
- open questions:
  - Automatic failover or a manual switch?
  - Which provider is primary?
  - Retry budget and ordering between providers?
  - Should batch reports mention which provider handled each email?

---

## US-003 — Provider-neutral inbound contract and provider-owned settings

- status: done
- value: a second provider must be addable without branching the core. Today the
  inbound route imports Resend's SDK and the core settings know Resend's keys.
- acceptance:
  - `EmailReceiver` exposes a transport-level entry point (raw body plus
    headers); each provider verifies and parses its own format.
  - `routes/` contains no provider SDK imports or provider-specific signature
    code.
  - `POST /api/v1/receive/{provider}` dispatches to that provider, and
    `POST /api/v1/receive` remains as an alias for the active provider.
  - Forwarding uses the active provider's sender, not a hardcoded one.
  - Provider settings live in the provider package; core `Settings` keeps only
    generic fields.
  - Health and webhook reporting delegate to the provider instead of reading
    Resend keys in the core.
  - Tests cover valid and invalid signatures, unknown providers, forwarding
    through the active sender and settings isolation.
  - An ADR, the contracts document and the webhook sequence are updated.
- open questions:
  - Keep `/api/v1/receive` indefinitely as an alias, or deprecate it?
  - Does health delegation belong in this story or a follow-up?
  - Keep the `RESEND_*` env var names unchanged for compatibility?

---

## How to add a story

1. Append a `## US-00N — Title` section.
2. Fill `status`, `value`, `acceptance` and `open questions`.
3. Do not write activities or tasks here; that is the orchestrator's job.
