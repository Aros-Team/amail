# 005 — Provider-owned inbound webhook contract

- **Status:** accepted
- **Date:** 2026-12-04
- **Activity:** ACT-01, ACT-03, ACT-04 (US-003)
- **Deciders:** Jorge

## Context

Before this decision the inbound path was the last piece of core code that
depended on a concrete provider. `routes/messages.py` imported the Resend SDK,
read the `svix-*` headers itself and called `resend.Webhooks.verify` over the
raw body. The route therefore knew the sender's transport, its signing scheme
and its settings.

`ResendReceiver` had a second coupling: when no sender was injected it built a
`ResendSender`, so forwarding ignored the active provider and a mock or a future
provider could not reuse the pipeline.

US-001 adds a second provider. US-003 removes the inbound coupling first, so
that provider can plug in without branching the core: the entry point must be
provider-neutral while the current Resend deployment keeps the same observable
behavior (same signatures, same `400`/`500` mapping, same forwarding output).

The same coupling existed in settings and health. Core `Settings` read
`RESEND_*` values, and the health routes knew how to probe Resend. The decision
below also moves those concerns into the provider package.

## Decision

The provider owns its inbound transport. The core calls one provider-neutral
method and never imports a provider SDK:

```text
EmailReceiver.handle(raw_body: bytes, headers: Mapping[str, str]) -> dict
```

`handle` verifies the transport (signature, timestamp, decoding), parses the
raw body into the provider's payload, and delegates to `receive(payload)`, which
stays the provider-specific processing step. A verification or decode failure
raises `WebhookVerificationError` from `amail.contracts.receiver`; the route maps
that typed error to its HTTP response.

The provider injects its own sender into the receiver at construction:

```python
class ResendProvider(EmailProvider):
    def __init__(self) -> None:
        self.sender = ResendSender()
        self.receiver = ResendReceiver(sender=self.sender)
```

`ResendReceiver` keeps an optional `sender` parameter for tests and only falls
back to `ResendSender()` when none is provided. `MockReceiver.handle` decodes
JSON without a signature and returns an ignored outcome for invalid JSON, so the
mock provider exercises the same entry point.

Settings and health follow the same rule. Each provider package owns a settings
class with its own environment prefix (`ResendSettings` maps `RESEND_*`, so the
deployed variable names do not change). The provider exposes two health
methods, `check_health()` and `webhook_status()`; the `/health/provider` and
`/health/webhook` routes delegate to the active provider and only remap the
result to HTTP.

## Alternatives considered

| Alternative | Why not |
| --- | --- |
| Keep verification in the route with a provider switch | Core keeps importing every provider SDK and knowing each signing scheme; a new provider edits the route. |
| Pass only the parsed payload to `receive` | Verification stays in the core, so the core still needs the provider transport and secret. |
| Let the receiver build its own sender | Forwarding bypasses the active provider and duplicates SDK configuration. |
| Raise raw `ValueError` from `handle` | The route would catch provider internals; a typed contract error is stable and testable. |

## Consequences

- **Positive:** the core no longer imports a provider SDK for inbound mail; a new
  provider implements `handle` next to its sender and registers itself.
- **Positive:** forwarding uses the sender injected by the active provider, so
  the inbound and outbound paths agree on the provider.
- **Positive:** provider credentials moved into the provider package
  (`ResendSettings`); core `Settings` keeps generic fields only, and the
  `RESEND_*` environment variable names are unchanged.
- **Positive:** `/health/provider` and `/health/webhook` delegate to
  `check_health()` and `webhook_status()`, so health follows the active provider
  instead of hardcoding Resend in the routes.
- **Negative:** every receiver must implement both `handle` and `receive`; the
  two-step split (transport verification, then processing) must be documented in
  each provider.
- **Implemented:** ACT-02 moved the route to `receiver.handle` and removed its
  Resend import; ACT-03/04 moved settings and health reporting into the
  provider. ACT-05 updates the architecture rules, contracts and sequence.
- **Follow-up:** keep `/api/v1/receive` as an alias until the deprecation
  question in US-003 is answered.

## References

- `docs/planning/contracts.md` — "Inbound webhook", "Health API" and "Provider
  contract".
- `docs/planning/sequences/webhook.puml` — inbound flow (route delegates to
  `handle`).
- `docs/planning/architecture.md` — layer rules (no route-side SDK exception).
- Related ADRs: `003-provider-architecture.md` (registry, protocols, injection).
