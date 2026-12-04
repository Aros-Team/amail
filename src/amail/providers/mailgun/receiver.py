"""Inbound email handling for the Mailgun provider."""

import hashlib
import hmac
import time
from collections.abc import Mapping
from html import escape
from typing import Any
from urllib.parse import parse_qs

from amail.config.routing import load_routing_config
from amail.contracts.receiver import WebhookVerificationError
from amail.contracts.sender import EmailSender
from amail.logging_config import get_logger
from amail.providers.mailgun.sender import MailgunSender
from amail.providers.mailgun.settings import get_mailgun_settings

log = get_logger(__name__)

# Mailgun webhooks are signed forms: replay and clock-skew windows.
MAX_AGE_SECONDS = 15 * 60
MAX_FUTURE_SECONDS = 5 * 60


class MailgunReceiver:
    """
    Receive Mailgun inbound webhooks and forward matching emails.

    Mailgun posts an ``application/x-www-form-urlencoded`` body whose signature
    is an HMAC-SHA256 of ``timestamp + token`` keyed with the webhook signing
    key. :meth:`handle` verifies that transport, then :meth:`receive` resolves
    the recipient through the routing contract and forwards the message body
    with the injected sender.
    """

    def __init__(self, sender: EmailSender | None = None) -> None:
        self.settings = get_mailgun_settings()
        self.sender = sender or MailgunSender()

    def handle(self, raw_body: bytes, headers: Mapping[str, str]) -> dict[str, Any]:
        """
        Verify a Mailgun inbound webhook and process its form payload.

        The signature, timestamp and token travel in the form body, so
        ``headers`` is accepted for contract parity and otherwise ignored.

        Args:
            raw_body: The unparsed request body.
            headers: HTTP headers, accepted but unused.

        Returns:
            The outcome from :meth:`receive`.

        Raises:
            WebhookVerificationError: If the body is not form-encoded UTF-8, a
                required field is missing, no signing key is configured, the
                signature does not match or the timestamp falls outside the
                accepted window.

        """
        try:
            form = parse_qs(raw_body.decode("utf-8"), keep_blank_values=True)
        except UnicodeDecodeError as e:
            raise WebhookVerificationError("Invalid Mailgun webhook body") from e

        fields = {key: values[0] for key, values in form.items() if values}
        signature = fields.get("signature")
        timestamp = fields.get("timestamp")
        token = fields.get("token")
        if not signature or not timestamp or not token:
            raise WebhookVerificationError("Missing Mailgun webhook fields")

        if not self.settings.webhook_signing_key:
            raise WebhookVerificationError("Missing Mailgun webhook signing key")

        if not self._is_valid_signature(signature, timestamp, token):
            raise WebhookVerificationError("Invalid Mailgun webhook signature")

        self._check_timestamp(timestamp)

        return self.receive(fields)

    def receive(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Resolve the recipient and forward the inbound email body."""
        from_email = str(payload.get("from", ""))
        recipient = str(payload.get("recipient", ""))
        subject = str(payload.get("subject", "No subject"))
        html_body = payload.get("body-html")
        text_body = payload.get("body-plain")

        log.info("mailgun_receive", recipient=recipient)

        routing = load_routing_config()
        if routing is None:
            return {"status": "error", "reason": "routing config missing"}

        forwards = routing.resolve([recipient])
        if not forwards:
            return {"status": "ignored", "reason": "no forward targets"}

        safe_from = escape(from_email)
        safe_subject = escape(subject)
        forward_subject = f"FWD: {safe_subject} (from: {safe_from})"

        if html_body:
            self.sender.send(to=forwards, subject=forward_subject, html=str(html_body))
        elif text_body:
            self.sender.send(to=forwards, subject=forward_subject, text=str(text_body))
        else:
            fallback = (
                f"<p>Forwarded email from: {safe_from}</p>"
                f"<p>Subject: {safe_subject}</p>"
            )
            self.sender.send(to=forwards, subject=forward_subject, html=fallback)

        log.info("mailgun_forward", forwarded_to=forwards)
        return {"status": "forwarded", "forwarded_to": forwards}

    def _is_valid_signature(self, signature: str, timestamp: str, token: str) -> bool:
        """Return whether the signature matches the expected HMAC digest."""
        expected = hmac.new(
            self.settings.webhook_signing_key.encode(),
            f"{timestamp}{token}".encode(),
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, signature)

    def _check_timestamp(self, timestamp: str) -> None:
        """Reject timestamps outside the replay and clock-skew window."""
        try:
            sent_at = int(timestamp)
        except ValueError as e:
            raise WebhookVerificationError("Invalid Mailgun webhook timestamp") from e

        now = time.time()
        if now - sent_at > MAX_AGE_SECONDS:
            raise WebhookVerificationError("Expired Mailgun webhook timestamp")
        if sent_at - now > MAX_FUTURE_SECONDS:
            raise WebhookVerificationError("Mailgun webhook timestamp is in the future")
