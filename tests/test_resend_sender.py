"""Tests for Resend outbound error classification, including quota mapping."""

from unittest.mock import MagicMock, patch

import pytest

from amail.providers.resend.errors import (
    ResendAPIError,
    ResendConnectionError,
    ResendRateLimitError,
    ResendServerError,
)
from amail.providers.resend.sender import ResendSender


class FakeSDKError(Exception):
    """Stand-in for a Resend SDK failure carrying an HTTP status."""

    def __init__(self, message: str, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


def _make_sender() -> ResendSender:
    """Build a sender without reading real credentials."""
    settings = MagicMock(api_key="re_test_key")
    with patch(
        "amail.providers.resend.sender.get_resend_settings",
        return_value=settings,
    ):
        return ResendSender()


def _send(sender: ResendSender, error: Exception) -> dict[str, object]:
    """Send one email with the SDK forced to raise ``error``."""
    with (
        patch(
            "amail.providers.resend.sender.resend.Emails.send",
            side_effect=error,
        ),
        patch(
            "amail.providers.resend.sender.load_routing_config",
            return_value=None,
        ),
    ):
        return sender.send(["to@example.com"], "Hello", text="Body")


@pytest.mark.parametrize(
    ("status", "message"),
    [
        (402, "payment required"),
        (403, "quota exceeded"),
        (403, "no credits remaining"),
        (403, "plan limit reached"),
    ],
)
def test_send_maps_payment_required_and_quota_messages_to_quota_exceeded(
    status: int, message: str
) -> None:
    """402 and quota-like 403 responses carry the quota_exceeded error type."""
    sender = _make_sender()

    with pytest.raises(ResendAPIError) as exc_info:
        _send(sender, FakeSDKError(message, status))

    assert exc_info.value.error_type == "quota_exceeded"
    assert exc_info.value.status_code == status


def test_send_keeps_plain_403_as_client_error() -> None:
    """A 403 without quota language stays a non-failover client error."""
    sender = _make_sender()

    with pytest.raises(ResendAPIError) as exc_info:
        _send(sender, FakeSDKError("forbidden", 403))

    assert exc_info.value.error_type == "client_error"
    assert exc_info.value.status_code == 403


def test_send_keeps_400_as_validation_error() -> None:
    """A bad payload is still a validation error and never a quota error."""
    sender = _make_sender()

    with pytest.raises(ResendAPIError) as exc_info:
        _send(sender, FakeSDKError("invalid recipient", 400))

    assert exc_info.value.error_type == "validation_error"
    assert exc_info.value.status_code == 400


def test_send_keeps_429_as_rate_limit() -> None:
    """Rate limiting still maps to the retryable rate-limit error."""
    sender = _make_sender()

    with pytest.raises(ResendRateLimitError) as exc_info:
        _send(sender, FakeSDKError("rate limit", 429))

    assert exc_info.value.error_type == "rate_limit"
    assert exc_info.value.status_code == 429


def test_send_raises_connection_error_with_connection_error_type() -> None:
    """A transport failure carries no status and declares connection_error."""
    sender = _make_sender()

    with pytest.raises(ResendConnectionError) as exc_info:
        _send(sender, Exception("connection timed out"))

    assert exc_info.value.error_type == "connection_error"
    assert exc_info.value.status_code is None


def test_send_raises_server_error_with_status_and_server_error_type() -> None:
    """A 5xx failure keeps its status and declares server_error."""
    sender = _make_sender()

    with pytest.raises(ResendServerError) as exc_info:
        _send(sender, FakeSDKError("unavailable", 503))

    assert exc_info.value.error_type == "server_error"
    assert exc_info.value.status_code == 503
