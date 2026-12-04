"""Inbound email handling for the Resend provider."""

import json
import time
from collections.abc import Mapping
from html import escape
from typing import Any

import resend

from amail.config.routing import load_routing_config
from amail.contracts.receiver import WebhookVerificationError
from amail.contracts.sender import EmailSender
from amail.logging_config import get_logger
from amail.providers.resend.sender import ResendSender
from amail.providers.resend.settings import get_resend_settings

log = get_logger(__name__)


class ResendReceiver:
    """Receive Resend webhooks and forward matching emails."""

    def __init__(self, sender: EmailSender | None = None) -> None:
        self.settings = get_resend_settings()
        self.sender = sender or ResendSender()

    def handle(self, raw_body: bytes, headers: Mapping[str, str]) -> dict[str, Any]:
        """
        Verify the Svix signature and process a raw Resend webhook.

        Verification uses the same payload, id, timestamp, signature and secret
        that the Resend SDK documents. Header names are matched
        case-insensitively so the receiver works with any HTTP server.

        Args:
            raw_body: The unparsed request body.
            headers: HTTP headers carrying the ``svix-id``, ``svix-timestamp``
                and ``svix-signature`` values.

        Returns:
            The outcome from :meth:`receive`.

        Raises:
            WebhookVerificationError: If the headers are missing, the signature
                does not match or the body is not valid JSON.

        """
        normalized = {key.lower(): value for key, value in headers.items()}
        svix_id = normalized.get("svix-id")
        svix_timestamp = normalized.get("svix-timestamp")
        svix_signature = normalized.get("svix-signature")
        if svix_id is None or svix_timestamp is None or svix_signature is None:
            raise WebhookVerificationError("Missing Svix webhook headers")

        try:
            verify_options: resend.VerifyWebhookOptions = {
                "payload": raw_body.decode("utf-8"),
                "headers": {
                    "id": svix_id,
                    "timestamp": svix_timestamp,
                    "signature": svix_signature,
                },
                "webhook_secret": self.settings.webhook_secret,
            }
            resend.Webhooks.verify(verify_options)
        except Exception as e:
            raise WebhookVerificationError(
                "Webhook signature verification failed"
            ) from e

        try:
            payload = json.loads(raw_body)
        except Exception as e:
            raise WebhookVerificationError("Invalid webhook payload") from e

        return self.receive(payload)

    def receive(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Process an inbound webhook payload and return the outcome."""
        event_type = payload.get("type")

        if event_type != "email.received":
            return {"status": "ignored", "reason": "event type not supported"}

        email_data = payload.get("data", {})
        from_email = email_data.get("from", "")
        subject = email_data.get("subject", "No subject")
        to_emails = email_data.get("to", [])
        email_id = email_data.get("email_id", "")

        routing = load_routing_config()
        if routing is None:
            return {"status": "error", "reason": "routing config missing"}

        forwards = routing.resolve(to_emails)
        if not forwards:
            return {"status": "ignored", "reason": "no forward targets"}

        log.info("email_content_fetch_start", email_id=email_id)
        html = self._get_email_content(email_id)

        if not html:
            log.warning("email_content_empty", email_id=email_id)
            safe_from = escape(from_email)
            safe_subject = escape(subject)
            html = (
                f"<p>Forwarded email from: {safe_from}</p>"
                f"<p>Subject: {safe_subject}</p>"
            )

        safe_subject = escape(subject)
        safe_from = escape(from_email)

        self.sender.send(
            to=forwards,
            subject=f"FWD: {safe_subject} (from: {safe_from})",
            html=html,
        )
        return {"status": "forwarded", "forwarded_to": forwards}

    def _get_email_content(self, email_id: str) -> str | None:
        for attempt in range(3):
            try:
                log.info(
                    "email_content_fetch_retry", attempt=attempt + 1, email_id=email_id
                )
                response = resend.Emails.Receiving.get(email_id=email_id)
                log.debug("email_content_response", has_response=response is not None)

                if isinstance(response, dict):
                    email_info = response.get("data") or response
                    content = email_info.get("html") or email_info.get("text")
                    if content:
                        log.info(
                            "email_content_fetched",
                            content_length=len(content),
                            email_id=email_id,
                        )
                        return content
                    log.warning(
                        "email_content_missing_fields",
                        available_keys=list(email_info.keys()) if email_info else [],
                    )
            except Exception as e:
                log.error(
                    "email_content_fetch_exception", error=str(e), email_id=email_id
                )

            if attempt < 2:
                log.info("email_content_retry_wait", attempt=attempt + 1)
                time.sleep(2)

        return None
