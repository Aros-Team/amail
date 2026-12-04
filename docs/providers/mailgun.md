# Mailgun Provider Setup

Mailgun is the optional second email provider for Amail. Resend stays the
default; Mailgun is selected with `EMAIL_PROVIDER=mailgun`, or listed in
`EMAIL_FALLBACK_PROVIDERS` as an ordered outbound fallback. This guide covers
the free plan, API credentials, domain verification, inbound routes, webhook
signing and failover.

The integration decision is recorded in
[ADR-006](../planning/adr/006-adopt-mailgun-second-provider.md).

## 1. Free Plan Limits

Mailgun's free plan is enough for a small deployment:

- **100 emails/day**
- **One custom sending domain**
- **One inbound route**
- **No credit card required**

The free plan is enough for a small deployment; beyond 100 emails a day or a
second inbound route, a paid plan is required.

## 2. Get Your Credentials

### API key

1. Sign up at [mailgun.com](https://www.mailgun.com/).
2. Open [API security](https://app.mailgun.com/settings/api_security).
3. Copy the **Private API key**. It normally starts with `key-`.

### Region

Mailgun runs two independent regions. The API key, domain and webhook signing
key all belong to one region, so the host must match:

| `MAILGUN_REGION` | API host |
| --- | --- |
| `us` (default) | `https://api.mailgun.net` |
| `eu` | `https://api.eu.mailgun.net` |

Any value other than `eu` falls back to the US host, so a typo never breaks
sending. Set the region explicitly if your account was created in the EU.

### Webhook signing key

Open the domain's **Webhooks** settings and copy the **HTTP webhook signing
key**. This is separate from the private API key. The receiver uses it to verify
inbound requests; an empty key makes every inbound request fail verification.

## 3. Verify Your Sending Domain

1. Open [Sending domains](https://app.mailgun.com/sending-domains).
2. Add the domain you send from, for example `example.com`.
3. Add the DNS records Mailgun shows:
   - **SPF** (`TXT`) so receivers trust the sending host;
   - **DKIM** (`TXT`) so messages are signed;
   - **MX** records for the domain that receives mail.
4. Wait for Mailgun to report the domain as verified.

Once the domain is verified, Amail sends from `noreply@<domain>` by default. A
send can override the sender with `from_email`.

## 4. Configure the Inbound Route

Mailgun receives mail through MX records. If the root domain already receives
mail (Google Workspace, Microsoft 365, a personal mail server), pointing its MX
records at Mailgun would break that mailbox. The same applies to a second email
provider: Resend and Mailgun cannot both own the MX for the same name, because
mail is delivered to one provider, not balanced between them. If Resend owns
`example.com`, use Mailgun for outbound only or give it a dedicated inbound
subdomain.

**Use an inbound subdomain.** For example, keep `example.com` for human mail and
send inbound mail to `mg.example.com`:

- `MAILGUN_DOMAIN=mg.example.com` is the verified sending domain;
- the MX records for `mg.example.com` point to Mailgun.

Then create a catch-all route:

1. Open [Receiving routes](https://app.mailgun.com/receiving/routes).
2. Create a route with expression `.*@mg.example.com` (catch-all for the
   subdomain).
3. Set the action to forward to your Amail instance:

   ```
   forward("https://your-host/api/v1/receive/mailgun")
   ```

4. Save and enable the route.

Mailgun stores the message and POSTs a form-encoded webhook to that URL. The
provider-scoped path is the primary one; `/api/v1/receive` remains an alias for
the active `EMAIL_PROVIDER`.

## 5. Webhook Signing

Mailgun signs inbound webhooks with the HTTP webhook signing key. The form body
carries:

| Field | Meaning |
| --- | --- |
| `signature` | Hex HMAC-SHA256 digest |
| `timestamp` | Unix time when Mailgun signed the request |
| `token` | Random token, unique per delivery |
| `from` | Envelope sender |
| `recipient` | Recipient address that matched the route |
| `subject` | Message subject |
| `body-html` | HTML body, when present |
| `body-plain` | Plain-text body, when present |

The receiver computes:

```text
HMAC-SHA256(key=MAILGUN_WEBHOOK_SIGNING_KEY, message=timestamp + token)
```

and compares the hex digest in constant time. It rejects a request when:

- `signature`, `timestamp` or `token` is missing;
- no signing key is configured;
- the digest does not match;
- the timestamp is older than **15 minutes** (replay window);
- the timestamp is more than 5 minutes in the future (clock skew).

A rejected request raises `WebhookVerificationError`, which the route maps to
`400`. The raw body is never trusted before verification.

## 6. Environment Variables

```bash
EMAIL_PROVIDER=mailgun
MAILGUN_API_KEY=key-xxxxxxxxxxxxxxxx
MAILGUN_DOMAIN=mg.example.com
MAILGUN_WEBHOOK_SIGNING_KEY=xxxxxxxxxxxxxxxx
MAILGUN_REGION=us            # or eu
```

| Variable | Required | Description |
| --- | --- | --- |
| `EMAIL_PROVIDER` | Yes | Set to `mailgun` to activate the provider |
| `EMAIL_FALLBACK_PROVIDERS` | No | Comma-separated fallbacks, tried in order after the primary; outbound only |
| `MAILGUN_API_KEY` | Yes | Private API key, used for Basic auth |
| `MAILGUN_DOMAIN` | Yes | Verified sending domain, also used in the send URL |
| `MAILGUN_WEBHOOK_SIGNING_KEY` | Yes* | HTTP webhook signing key |
| `MAILGUN_REGION` | No | `us` (default) or `eu` |

*Required for inbound forwarding; without it every webhook is rejected.

The routing contract (`AMAIL_ROUTES`, `AMAIL_ROUTES_FILE` or
`config/amail.yml`) still supplies the domain and forward targets. Example:

```yaml
domain: mg.example.com

inbound:
  - to: support
    forwards:
      - ops@team.example.com

fallback:
  forwards: []
```

## 7. Verify It Works

Check provider connectivity:

```bash
curl http://localhost:8000/health/provider
```

Expected `200` response:

```json
{
  "status": "healthy",
  "latency_ms": 0.0,
  "status_code": 200,
  "timestamp": "2026-12-04T00:00:00+00:00"
}
```

Mailgun uses the provider's default health probe: the endpoint reports the
service as healthy without calling the Mailgun API. A send is the definitive
outbound check.

Check webhook readiness:

```bash
curl http://localhost:8000/health/webhook
```

The response reports `webhook_secret_configured` and `routes_loaded`; `status`
is `configured` only when both are true. Use a test message to the catch-all
route to confirm the full inbound path.

A test send:

```bash
curl -X POST http://localhost:8000/api/v1/send \
  -H "Content-Type: application/json" \
  -H "X-API-Key: YOUR_API_KEY" \
  -d '{
    "to": "user@example.com",
    "subject": "Hello from Mailgun",
    "body": "This is a test email."
  }'
```

## 8. Outbound Failover (Optional)

Either provider can be the primary or the fallback. Mailgun is primary when
`EMAIL_PROVIDER=mailgun`; to use it as a fallback, keep Resend (or another
provider) as `EMAIL_PROVIDER` and list Mailgun in `EMAIL_FALLBACK_PROVIDERS`.

```
EMAIL_PROVIDER=resend
EMAIL_FALLBACK_PROVIDERS=mailgun
```

- **Order:** the list is comma-separated and tried in order after the primary.
  Empty means no failover.
- **Triggers:** quota exhaustion (`402`, or `403` with `quota`, `credit` or
  `limit` in the message), authentication (`401`/`403`), rate limit (`429`),
  connection failures and `5xx`.
- **No failover:** validation and unknown errors stay with the current provider.
- **Retry budget:** the primary keeps `max_attempts` (3 by default); Mailgun as a
  fallback gets one attempt.
- **Duplicates:** a timeout or `5xx` after Mailgun accepted the message is
  ambiguous; the fallback may deliver a second copy. The 100 emails/day quota
  still applies to any fallback traffic.
- **Inbound:** never fails over. MX records point to one provider. Mailgun
  receives only on the name or subdomain whose MX it owns; on a shared sending
  domain it is outbound-only.

ADR-007 records the decision.

## 9. Limitations

- **Attachments are not forwarded.** The receiver forwards `body-html` or
  `body-plain` only; attachment parts are dropped.
- **One inbound route on the free plan.** A second address or domain needs a
  paid plan or a broader catch-all expression.
- **100 emails/day.** Batch sends and fallback traffic count against the same
  quota; when Mailgun is the primary, exhaustion triggers failover to a
  configured fallback.
- **15-minute replay window.** A webhook delayed by more than 15 minutes is
  rejected and the message is not forwarded.
- **Failover is outbound only.** Switching the primary provider is still an
  environment change plus a restart, while `EMAIL_FALLBACK_PROVIDERS` covers
  quota, auth, rate-limit, connection and `5xx` failures within a send. Inbound
  stays with one MX owner.
