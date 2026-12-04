# Amail — Overview

> Reconstructed from the code and the previous `docs/architecture.md` on
> 2026-12-04. The code wins for facts; this document states intent.

## 1. What it is

Amail is a lightweight, self-hosted email microservice. It exposes a REST API to
send single and batch emails, receives inbound email through a provider webhook,
and forwards accepted inbound messages to configured destinations. Resend is the
default provider; Mailgun is an optional second provider (ADR-006); the Mock
provider runs without credentials. Sends can optionally fail over from the
primary to ordered fallbacks (ADR-007); inbound stays single-provider.

It exists so that a small team or product can own its email surface without
running a mail server, a database or a mailbox store. Everything is stateless:
configuration comes from the environment and a declarative YAML contract.

## 2. Who uses it

| Actor | Needs |
| --- | --- |
| Application developer | Send transactional email with one HTTP call and typed errors |
| Service operator | Deploy a container, set secrets, configure inbound routing |
| Inbound sender | Email an address on the configured domain and reach the right destination |
| Provider (Resend, Mailgun) | Deliver outbound mail and push inbound events to the webhook endpoint |

## 3. Goals

- Reliable delivery: retries, typed error classification, best-effort batches,
  and optional ordered outbound failover (ADR-007).
- Observable behavior: structured logs with `request_id` and `duration_ms`.
- Extensible providers: registry plus Protocol contracts; swap by env var.
- Minimal surface: no database, no storage, no templates.

## 4. Non-goals

- A mailbox or IMAP/JMAP server. Amail forwards; it does not store mail.
- An MTA that delivers directly to the internet. Delivery is delegated to a
  provider with authenticated domains.
- A template engine or campaign tool. The template subsystem was removed; sends
  carry plain text (or HTML from internal reports).
- Inbound redundancy across providers. The MX records for a name resolve to one
  provider, so receiving is single-provider per domain. Failover is outbound
  only; two providers may still share a domain for sending.
- Multi-tenant accounts, users or billing.

A non-goal is a decision, not a backlog item. Reversing one requires a story and
an ADR.

## 5. Success

The foundation is successful when:

- a new developer can explain send, receive and forward after reading
  `docs/planning/`;
- a provider can be added without touching routes or services;
- the OpenAPI document describes every endpoint and error shape;
- `uv run python scripts/harness.py --story US-xxx` proves the change and the user
  approves it.

## 6. Glossary

| Term | Meaning |
| --- | --- |
| Provider | Class implementing `EmailProvider` with a `sender` and optional `receiver` |
| Sender | Implementation of the `EmailSender` Protocol: `send` and `send_with_retry` |
| Receiver | Implementation of the `EmailReceiver` Protocol: turns a provider event into a forwarding outcome |
| Routing contract | `config/amail.yml` (or env): domain, inbound rules, fallback |
| Forwarding | Re-sending an accepted inbound message to the resolved targets |
| Batch report | HTML failure summary sent to `ADMIN_EMAIL` when a batch has failures |

## 7. Open questions

- Outbound failover was resolved on 2026-12-04 (ADR-007): it is optional, off by
  default, and enabled with the ordered `EMAIL_FALLBACK_PROVIDERS` list. Inbound
  remains single-provider per domain because MX resolves to one host.
- Should inbound attachment handling become part of the contract? Today only the
  message body is forwarded.
