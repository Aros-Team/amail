"""Integration tests for the provider-neutral inbound webhook routes."""

import json
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from amail.contracts.receiver import WebhookVerificationError
from amail.main import app
from amail.middleware.rate_limit import reset_rate_limits

client = TestClient(app)

RAW_BODY = json.dumps(
    {
        "type": "email.received",
        "data": {
            "email_id": "em_123",
            "from": "sender@example.com",
            "to": ["support@test.example.com"],
            "subject": "Test Email",
        },
    }
).encode()

VALID_HEADERS = {
    "svix-id": "msg_testid",
    "svix-timestamp": "1700000000",
    "svix-signature": "v1,deadbeef",
}


@pytest.fixture(autouse=True)
def _reset_limiter() -> None:
    """Start every test with a clean rate-limit window."""
    reset_rate_limits()


def _provider_with(receiver: MagicMock | None) -> MagicMock:
    """Build a fake provider exposing the given receiver."""
    provider = MagicMock()
    provider.receiver = receiver
    return provider


def test_receive_alias_uses_the_active_provider() -> None:
    """POST /api/v1/receive dispatches through the active provider."""
    receiver = MagicMock()
    receiver.handle.return_value = {"status": "forwarded"}
    provider = _provider_with(receiver)

    with patch(
        "amail.routes.messages.get_provider", return_value=provider
    ) as get_provider:
        resp = client.post("/api/v1/receive", content=RAW_BODY, headers=VALID_HEADERS)

    assert resp.status_code == 200
    assert resp.json() == {"status": "forwarded"}
    get_provider.assert_called_once_with(None)

    raw_body, headers = receiver.handle.call_args.args
    assert raw_body == RAW_BODY
    assert headers["svix-id"] == "msg_testid"
    assert headers["svix-timestamp"] == "1700000000"
    assert headers["svix-signature"] == "v1,deadbeef"


def test_receive_named_route_dispatches_to_the_named_provider() -> None:
    """POST /api/v1/receive/resend asks the registry for that provider."""
    receiver = MagicMock()
    receiver.handle.return_value = {"status": "ignored"}
    provider = _provider_with(receiver)

    with patch(
        "amail.routes.messages.get_provider", return_value=provider
    ) as get_provider:
        resp = client.post(
            "/api/v1/receive/resend", content=RAW_BODY, headers=VALID_HEADERS
        )

    assert resp.status_code == 200
    assert resp.json() == {"status": "ignored"}
    get_provider.assert_called_once_with("resend")
    receiver.handle.assert_called_once()


def test_receive_unknown_provider_returns_404() -> None:
    """An unregistered provider name is reported as not found."""
    with patch(
        "amail.routes.messages.get_provider",
        side_effect=ValueError("Unknown provider: unknown"),
    ):
        resp = client.post(
            "/api/v1/receive/unknown", content=RAW_BODY, headers=VALID_HEADERS
        )

    assert resp.status_code == 404
    assert resp.json()["detail"] == "Unknown provider: unknown"


def test_receive_provider_without_receiver_returns_500() -> None:
    """A provider without an inbound receiver cannot process webhooks."""
    with patch(
        "amail.routes.messages.get_provider",
        return_value=_provider_with(None),
    ):
        resp = client.post("/api/v1/receive", content=RAW_BODY, headers=VALID_HEADERS)

    assert resp.status_code == 500
    assert resp.json()["detail"] == "No receiver configured for active provider"


def test_receive_verification_error_returns_400_with_its_message() -> None:
    """A typed verification failure is a client error and keeps its message."""
    receiver = MagicMock()
    receiver.handle.side_effect = WebhookVerificationError(
        "Missing Svix webhook headers"
    )

    with patch(
        "amail.routes.messages.get_provider",
        return_value=_provider_with(receiver),
    ):
        resp = client.post("/api/v1/receive", content=RAW_BODY)

    assert resp.status_code == 400
    assert resp.json()["detail"] == "Missing Svix webhook headers"
    receiver.handle.assert_called_once()


def test_receive_invalid_signature_returns_400() -> None:
    """The existing invalid-signature behavior still returns 400."""
    receiver = MagicMock()
    receiver.handle.side_effect = WebhookVerificationError(
        "Webhook signature verification failed"
    )

    with patch(
        "amail.routes.messages.get_provider",
        return_value=_provider_with(receiver),
    ):
        resp = client.post("/api/v1/receive", content=RAW_BODY, headers=VALID_HEADERS)

    assert resp.status_code == 400
    assert resp.json()["detail"] == "Webhook signature verification failed"


def test_receive_error_outcome_returns_500() -> None:
    """A receiver outcome with status error becomes a server error."""
    receiver = MagicMock()
    receiver.handle.return_value = {
        "status": "error",
        "reason": "routing config missing",
    }

    with patch(
        "amail.routes.messages.get_provider",
        return_value=_provider_with(receiver),
    ):
        resp = client.post("/api/v1/receive", content=RAW_BODY, headers=VALID_HEADERS)

    assert resp.status_code == 500
    assert resp.json()["detail"] == "routing config missing"
