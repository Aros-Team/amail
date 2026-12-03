"""
Regression tests for the mock provider's send-with-retry contract.

`EMAIL_PROVIDER=mock` used to raise `AttributeError` because `MockSender`
implemented only `send`, while `EmailService` always calls `send_with_retry`.
These tests pin the sender contract directly and through the service facade.
"""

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
