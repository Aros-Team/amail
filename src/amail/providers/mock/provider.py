"""In-memory mock email provider for development and tests."""

import json
import uuid
from collections.abc import Mapping
from typing import Any

from amail.config.routing import load_routing_config
from amail.contracts.sender import EmailSender
from amail.logging_config import get_logger
from amail.providers.base import EmailProvider

log = get_logger(__name__)


class MockSender:
    """Mock email sender that never performs a network call."""

    def send(
        self,
        to: list[str],
        subject: str,
        html: str | None = None,
        text: str | None = None,
        options: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Simulate sending an email and return a mock result."""
        email_id = f"mock_{uuid.uuid4().hex[:12]}"
        body = text if text is not None else html
        log.info(
            "mock_send",
            to=to,
            subject=subject[:80],
            email_id=email_id,
            body=body[:80] if body else "",
            options=options,
        )
        return {"id": email_id, "request_id": str(uuid.uuid4())}

    def send_with_retry(
        self,
        to: list[str],
        subject: str,
        html: str | None = None,
        text: str | None = None,
        options: dict[str, Any] | None = None,
        max_attempts: int = 3,
    ) -> dict[str, Any]:
        """Send an email without retrying; the mock never fails transiently."""
        return self.send(
            to,
            subject,
            html=html,
            text=text,
            options=options,
        )


class MockReceiver:
    """Mock email receiver that answers without external services."""

    def __init__(self, sender: EmailSender | None = None) -> None:
        self.sender = sender

    def handle(self, raw_body: bytes, headers: Mapping[str, str]) -> dict[str, Any]:
        """
        Decode a raw JSON body and process it without a transport signature.

        Args:
            raw_body: The unparsed request body.
            headers: Accepted for contract parity and otherwise ignored.

        Returns:
            An ignored outcome for invalid JSON, otherwise the result of
            :meth:`receive`.

        """
        try:
            payload = json.loads(raw_body)
        except Exception:
            return {"status": "ignored", "reason": "invalid payload", "mock": True}
        return self.receive(payload)

    def receive(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Simulate processing an inbound email event."""
        event_type = payload.get("type")
        log.info("mock_receive", event_type=event_type)
        if event_type == "email.received":
            return {"status": "forwarded", "mock": True}
        return {"status": "ignored", "reason": "event type not supported", "mock": True}


class MockProvider(EmailProvider):
    """
    Provider wiring the mock sender and receiver together.

    The provider builds the sender and injects it into the receiver, matching the
    wiring of real providers.
    """

    name = "mock"

    def __init__(self) -> None:
        self.sender = MockSender()
        self.receiver = MockReceiver(sender=self.sender)

    def check_health(self) -> dict[str, Any]:
        """
        Report healthy without a network probe.

        Returns:
            A mapping with ``status`` healthy, zero latency and status code 200.

        """
        return {
            "status": "healthy",
            "latency_ms": 0.0,
            "status_code": 200,
        }

    def webhook_status(self) -> dict[str, Any]:
        """
        Report webhook readiness, treating the unsigned mock as configured.

        Returns:
            A mapping with ``webhook_secret_configured`` always true and
            ``routes_loaded`` from the routing contract loader.

        """
        return {
            "webhook_secret_configured": True,
            "routes_loaded": load_routing_config() is not None,
        }
