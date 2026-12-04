"""
Regression tests for the mock provider's send-with-retry contract.

`EMAIL_PROVIDER=mock` used to raise `AttributeError` because `MockSender`
implemented only `send`, while `EmailService` always calls `send_with_retry`.
These tests pin the sender contract directly and through the service facade.
"""

from unittest.mock import patch

from amail.config.routing import RoutingConfig
from amail.models.schemas import EmailRequest
from amail.providers.mock.provider import MockProvider, MockSender
from amail.services.email_service import EmailService


def test_mock_sender_send_with_retry_returns_mock_result() -> None:
    """The mock sender exposes send_with_retry and returns a mock id/request id."""
    result = MockSender().send_with_retry(
        to=["a@example.com"],
        subject="hi",
        text="body",
    )

    assert result["id"].startswith("mock_")
    assert result["request_id"]


def test_email_service_with_mock_provider_sends_successfully() -> None:
    """A service wired to the mock provider sends without an AttributeError."""
    service = EmailService(provider=MockProvider())

    response = service.send(EmailRequest(to="a@example.com", subject="hi", body="body"))

    assert response.success is True
    assert response.email_id


def test_mock_provider_check_health_is_healthy_with_zero_latency() -> None:
    """The mock provider reports healthy without a network probe."""
    assert MockProvider().check_health() == {
        "status": "healthy",
        "latency_ms": 0.0,
        "status_code": 200,
    }


def test_mock_provider_webhook_status_configured_with_routes() -> None:
    """The mock accepts unsigned JSON, so its webhook secret is always configured."""
    with patch(
        "amail.providers.mock.provider.load_routing_config",
        return_value=RoutingConfig(domain="example.com"),
    ):
        result = MockProvider().webhook_status()

    assert result == {
        "webhook_secret_configured": True,
        "routes_loaded": True,
    }


def test_mock_provider_webhook_status_missing_routes() -> None:
    """The mock provider reports routes_loaded from the routing loader."""
    with patch(
        "amail.providers.mock.provider.load_routing_config",
        return_value=None,
    ):
        result = MockProvider().webhook_status()

    assert result == {
        "webhook_secret_configured": True,
        "routes_loaded": False,
    }
