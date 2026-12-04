"""Contract tests for the provider-owned inbound webhook entry point."""

import base64
import hashlib
import hmac
import json
import time
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from amail.config.routing import InboundRule, RoutingConfig
from amail.contracts.receiver import WebhookVerificationError
from amail.providers.mock.provider import MockProvider, MockReceiver
from amail.providers.resend.provider import ResendProvider
from amail.providers.resend.receiver import ResendReceiver

_RAW_SECRET = b"test-webhook-key"
_WEBHOOK_SECRET = "whsec_" + base64.b64encode(_RAW_SECRET).decode()

_EMAIL_RECEIVED: dict[str, Any] = {
    "type": "email.received",
    "data": {
        "email_id": "em_123",
        "from": "sender@example.com",
        "to": ["support@test.example.com"],
        "subject": "Test Email",
    },
}


def _settings() -> MagicMock:
    settings = MagicMock()
    settings.webhook_secret = _WEBHOOK_SECRET
    return settings


def _headers(raw_body: bytes) -> dict[str, str]:
    message_id = "msg_testid"
    timestamp = str(int(time.time()))
    signed = f"{message_id}.{timestamp}.".encode() + raw_body
    digest = hmac.new(_RAW_SECRET, signed, hashlib.sha256).digest()
    signature = "v1," + base64.b64encode(digest).decode()
    return {
        "svix-id": message_id,
        "svix-timestamp": timestamp,
        "svix-signature": signature,
    }


def _sender() -> MagicMock:
    sender = MagicMock()
    sender.send.return_value = {"id": "sent_123"}
    return sender


def _routing() -> RoutingConfig:
    return RoutingConfig(
        domain="test.example.com",
        inbound=[InboundRule(to="support", forwards=["one@example.com"])],
    )


def test_resend_handle_valid_signature_forwards_via_injected_sender() -> None:
    """A valid Svix signature forwards through the sender given to the receiver."""
    raw_body = json.dumps(_EMAIL_RECEIVED).encode()
    sender = _sender()
    headers = {key.upper(): value for key, value in _headers(raw_body).items()}

    with (
        patch(
            "amail.providers.resend.receiver.get_resend_settings",
            return_value=_settings(),
        ),
        patch(
            "amail.providers.resend.receiver.load_routing_config",
            return_value=_routing(),
        ),
        patch.object(
            ResendReceiver,
            "_get_email_content",
            return_value="<p>Test content</p>",
        ),
        patch("amail.providers.resend.receiver.ResendSender") as real_sender,
    ):
        receiver = ResendReceiver(sender=sender)
        result = receiver.handle(raw_body, headers)

    assert result == {"status": "forwarded", "forwarded_to": ["one@example.com"]}
    call = sender.send.call_args
    assert call.kwargs["to"] == ["one@example.com"]
    assert call.kwargs["subject"] == "FWD: Test Email (from: sender@example.com)"
    real_sender.assert_not_called()


def test_resend_handle_invalid_signature_raises_verification_error() -> None:
    """A signature that does not match raises the typed verification error."""
    raw_body = json.dumps(_EMAIL_RECEIVED).encode()
    headers = _headers(raw_body)
    headers["svix-signature"] = "v1,deadbeef"

    with patch(
        "amail.providers.resend.receiver.get_resend_settings",
        return_value=_settings(),
    ):
        receiver = ResendReceiver(sender=_sender())

        with pytest.raises(WebhookVerificationError):
            receiver.handle(raw_body, headers)


def test_resend_handle_missing_signature_raises_verification_error() -> None:
    """A request without the signature header raises the typed verification error."""
    raw_body = json.dumps(_EMAIL_RECEIVED).encode()
    headers = _headers(raw_body)
    del headers["svix-signature"]

    with patch(
        "amail.providers.resend.receiver.get_resend_settings",
        return_value=_settings(),
    ):
        receiver = ResendReceiver(sender=_sender())

        with pytest.raises(WebhookVerificationError):
            receiver.handle(raw_body, headers)


def test_resend_handle_invalid_json_raises_verification_error() -> None:
    """A verified body that is not JSON raises the typed verification error."""
    raw_body = b"not-json"

    with (
        patch(
            "amail.providers.resend.receiver.get_resend_settings",
            return_value=_settings(),
        ),
        patch("resend.Webhooks.verify", new=MagicMock()),
    ):
        receiver = ResendReceiver(sender=_sender())

        with pytest.raises(WebhookVerificationError):
            receiver.handle(raw_body, _headers(raw_body))


def test_mock_handle_accepts_json_without_signature() -> None:
    """The mock receiver decodes JSON without any transport signature."""
    raw_body = json.dumps(_EMAIL_RECEIVED).encode()

    result = MockReceiver().handle(raw_body, {})

    assert result == {"status": "forwarded", "mock": True}


def test_mock_handle_invalid_json_is_ignored() -> None:
    """The mock receiver reports invalid JSON as ignored instead of raising."""
    result = MockReceiver().handle(b"not-json", {})

    assert result["status"] == "ignored"
    assert result["mock"] is True


def test_resend_provider_injects_its_sender_into_receiver() -> None:
    """ResendProvider passes the provider sender to its receiver."""
    with (
        patch("amail.providers.resend.provider.ResendSender") as sender_cls,
        patch(
            "amail.providers.resend.receiver.get_resend_settings",
            return_value=_settings(),
        ),
    ):
        provider = ResendProvider()

    assert isinstance(provider.receiver, ResendReceiver)
    assert provider.receiver.sender is provider.sender
    assert provider.sender is sender_cls.return_value


def test_mock_provider_injects_its_sender_into_receiver() -> None:
    """MockProvider passes the provider sender to its receiver."""
    provider = MockProvider()

    assert isinstance(provider.receiver, MockReceiver)
    assert provider.receiver.sender is provider.sender
