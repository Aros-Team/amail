# Resend Provider Setup

Resend is the default email provider for Amail. This guide covers account
setup, API keys, domain verification, webhook configuration and optional
outbound failover.

## 1. Create a Resend Account

Sign up at [resend.com](https://resend.com). The free tier includes:

- 100 emails/day
- 1 domain
- API access

## 2. Get Your API Key

1. Go to [API Keys](https://dashboard.resend.com/api-keys)
2. Click **Create API Key**
3. Name it (e.g., `amail-production`)
4. Copy the key — it starts with `re_` and is shown only once

Set it in your environment:

```
RESEND_API_KEY=re_xxxxxxxxxxxxxxxx
```

## 3. Verify Your Domain

1. Go to [Domains](https://dashboard.resend.com/domains)
2. Click **Add Domain**
3. Enter your domain (e.g., `example.com`)
4. Add the DNS records Resend provides (MX, TXT, CNAME)
5. Wait for verification (usually 5-15 minutes)

Once verified, Amail can send from any address at your domain. The default
sender is `noreply@{domain}`.

## 4. Webhook Setup (Inbound Email)

To receive and forward incoming emails, configure a Resend webhook:

1. Go to [Webhooks](https://dashboard.resend.com/webhooks)
2. Click **Add Endpoint**
3. Enter your Amail receive URL:
   ```
   https://your-domain.com/api/v1/receive/resend
   ```
   The generic `/api/v1/receive` URL still works as an alias for the active
   provider, but the provider-scoped URL is the primary one.
4. Select the **email.received** event
5. Copy the signing secret (starts with `whsec_`)

Set it in your environment:

```
RESEND_WEBHOOK_SECRET=whsec_xxxxxxxxxxxxxxxx
```

### Webhook Verification

The Resend receiver verifies every inbound webhook using Svix signature
validation before the payload is processed. This prevents spoofed or tampered
requests from being processed.

**One inbound owner per domain.** MX records point to a single provider, so
Resend and Mailgun cannot both receive mail for the same name. If another
provider owns the MX, use Resend for outbound only.

### Routing Contract

When an email arrives, Amail matches the recipient against your routing
contract (`config/amail.yml` or `AMAIL_ROUTES`) and forwards to the configured
targets.

Example contract:

```yaml
domain: example.com

inbound:
  - to: support
    forwards:
      - ops@team.example.com

  - to: team
    forwards:
      - ops@team.example.com
      - backup.team@example.com

fallback:
  forwards: []
```

See [`config/amail.example.yml`](https://github.com/aros-team/amail/blob/main/config/amail.example.yml) for the full
template.

## 5. Verify It Works

Check provider connectivity:

```bash
curl http://localhost:8000/health/provider
```

Expected response:

```json
{
  "status": "healthy",
  "latency_ms": 45.2,
  "status_code": 200,
  "timestamp": "2024-01-01T00:00:00+00:00"
}
```

Check webhook configuration:

```bash
curl http://localhost:8000/health/webhook
```

Expected response:

```json
{
  "status": "configured",
  "webhook_secret_configured": true,
  "routes_loaded": true,
  "timestamp": "2024-01-01T00:00:00+00:00"
}
```

## 6. Outbound Failover (Optional)

Either provider can be the primary or the fallback. Resend is primary when
`EMAIL_PROVIDER=resend`; to use it as a fallback, keep another provider as
`EMAIL_PROVIDER` and list Resend in `EMAIL_FALLBACK_PROVIDERS`.

```
EMAIL_PROVIDER=mailgun
EMAIL_FALLBACK_PROVIDERS=resend
```

- **Order:** `EMAIL_FALLBACK_PROVIDERS` is a comma-separated list tried in order
  after the primary. Empty means no failover.
- **Triggers:** quota exhaustion (`402`, or `403` with `quota`, `credit` or
  `limit` in the message), authentication (`401`/`403`), rate limit (`429`),
  connection failures and `5xx`.
- **No failover:** validation and unknown errors stay with the current provider,
  so a bad payload is not retried elsewhere.
- **Retry budget:** the primary keeps `max_attempts` (3 by default); each
  fallback gets one attempt.
- **Duplicates:** a timeout or `5xx` after Resend accepted the message is
  ambiguous; the fallback may deliver a second copy. Leave the fallback list
  empty if duplicates are unacceptable.
- **Inbound:** never fails over. MX records for a name point to one provider. If
  Resend owns them, it stays the inbound owner; another provider can share the
  domain for outbound only, or receive on a subdomain.

The decision is [ADR-007](../planning/adr/007-outbound-provider-failover.md).

## Environment Variables Summary

```
RESEND_API_KEY=re_xxxxx            # Required for sending
RESEND_WEBHOOK_SECRET=whsec_xxxxx  # Required for inbound
EMAIL_PROVIDER=resend              # Default, can be omitted
EMAIL_FALLBACK_PROVIDERS=mailgun   # Optional, ordered outbound failover
ADMIN_EMAIL=admin@example.com      # Optional, for batch failure reports
```
