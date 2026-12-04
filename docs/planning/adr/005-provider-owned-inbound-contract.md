# 005 — Provider-owned inbound webhook contract

- **Status:** accepted
- **Date:** 2026-12-04
- **Activity:** ACT-01 (US-003)
- **Deciders:** Jorge

## Context

The inbound path is the last piece of core code that depends on a concrete
provider. `routes/messages.py` imports the Resend SDK, reads the `svix-*`
headers itself and calls `resend.Webhooks.verify` over the raw body. The route
therefore knows the sender's transport, its signing scheme and its settings.

`ResendReceiver` has a second coupling: when no sender is injected it builds a
`ResendSender`, so forwarding ignores the active provider and a mock or a future
provider cannot reuse the pipeline.

US-003 adds a second provider and must make the inbound entry point
provider-neutral without changing the observable behavior of the current Resend
deployment (same signatures, same `400`/`500` mapping, same forwarding output).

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
- **Negative:** every receiver must implement both `handle` and `receive`; the
  two-step split (transport verification, then processing) must be documented in
  each provider.
- **Negative:** the old route still performs its own verification until ACT-02
  moves it to `handle`; during that window both paths coexist.
- **Follow-up:** update the webhook sequence diagram and the architecture rules
  once the route delegates; the route's Resend import is removed there.

## References

- `docs/planning/contracts.md` — "Inbound webhook" and "Provider contract".
- `docs/planning/sequences/webhook.puml` — inbound flow (updated with the route).
- `docs/planning/architecture.md` — layer rules (route-side SDK exception removed
  with the route change).
- Related ADRs: `003-provider-architecture.md` (registry, protocols, injection).
