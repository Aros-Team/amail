"""Tests for the Mailgun inbound webhook receiver."""

import hashlib
import hmac
import time
from unittest.mock import MagicMock, patch
from urllib.parse import urlencode

import pytest

from amail.config.routing import InboundRule, RoutingConfig
from amail.contracts.receiver import WebhookVerificationError
from amail.providers.mailgun.provider import MailgunProvider
from amail.providers.mailgun.receiver import MailgunReceiver

SIGNING_KEY = "test-signing-key"
TOKEN = "token-abc"
RECIPIENT = "support@example.com"


def _settings() -> MagicMock:
    """Return settings carrying the known Mailgun signing key."""
    settings = MagicMock()
    settings.webhook_signing_key = SIGNING_KEY
    return settings


def _sign(timestamp: str, token: str = TOKEN) -> str:
    """Return the hex HMAC-SHA256 Mailgun sends for a timestamp and token."""
    return hmac.new(
        SIGNING_KEY.encode(),
        f"{timestamp}{token}".encode(),
        hashlib.sha256,
    ).hexdigest()


def _body(
    *,
    timestamp: str | None = None,
    signature: str | None = None,
    token: str | None = TOKEN,
    include: tuple[str, ...] = ("signature", "timestamp", "token"),
    extra: dict[str, str] | None = None,
) -> bytes:
    """Build a signed form-encoded Mailgun inbound webhook body."""
    ts = timestamp if timestamp is not None else str(int(time.time()))
    fields: dict[str, str] = {
        "from": "sender@example.com",
        "recipient": RECIPIENT,
        "subject": "Hello",
        "body-html": "<p>Rich body</p>",
        "body-plain": "Plain body",
    }
    if "signature" in include:
        fields["signature"] = signature if signature is not None else _sign(ts)
    if "timestamp" in include:
        fields["timestamp"] = ts
    if "token" in include:
        fields["token"] = token if token is not None else TOKEN
    if extra:
        fields.update(extra)
    return urlencode(fields).encode()


def _routing(forwards: list[str] | None = None) -> RoutingConfig:
    """Return a routing contract that maps support to the given forwards."""
    return RoutingConfig(
        domain="example.com",
        inbound=[
            InboundRule(
                to="support",
                forwards=forwards if forwards is not None else ["one@example.com"],
            )
        ],
    )


def _sender() -> MagicMock:
    """Return a sender mock that records the forwarded email."""
    sender = MagicMock()
    sender.send.return_value = {"id": "sent_123"}
    return sender


def test_mailgun_receiver_valid_signature_forwards_via_injected_sender() -> None:
    """A valid signature forwards through the sender given to the receiver."""
    sender = _sender()

    with (
        patch(
            "amail.providers.mailgun.receiver.get_mailgun_settings",
            return_value=_settings(),
        ),
        patch(
            "amail.providers.mailgun.receiver.load_routing_config",
            return_value=_routing(),
        ),
        patch("amail.providers.mailgun.receiver.MailgunSender") as fallback,
    ):
        receiver = MailgunReceiver(sender=sender)
        result = receiver.handle(_body(), {})

    assert result == {"status": "forwarded", "forwarded_to": ["one@example.com"]}
    call = sender.send.call_args
    assert call.kwargs["to"] == ["one@example.com"]
    assert call.kwargs["subject"] == "FWD: Hello (from: sender@example.com)"
    assert call.kwargs["html"] == "<p>Rich body</p>"
    fallback.assert_not_called()


def test_mailgun_receiver_invalid_signature_raises_verification_error() -> None:
    """A signature that does not match raises the typed verification error."""
    with patch(
        "amail.providers.mailgun.receiver.get_mailgun_settings",
        return_value=_settings(),
    ):
        receiver = MailgunReceiver(sender=_sender())

        with pytest.raises(WebhookVerificationError):
            receiver.handle(_body(signature="deadbeef"), {})


def test_mailgun_receiver_empty_signing_key_raises_verification_error() -> None:
    """A configured-but-empty signing key is rejected instead of trusted."""
    settings = _settings()
    settings.webhook_signing_key = ""
    timestamp = str(int(time.time()))
    forged = hmac.new(
        b"",
        f"{timestamp}{TOKEN}".encode(),
        hashlib.sha256,
    ).hexdigest()

    with (
        patch(
            "amail.providers.mailgun.receiver.get_mailgun_settings",
            return_value=settings,
        ),
        patch(
            "amail.providers.mailgun.receiver.load_routing_config",
            return_value=_routing(),
        ),
    ):
        receiver = MailgunReceiver(sender=_sender())

        with pytest.raises(WebhookVerificationError):
            receiver.handle(_body(timestamp=timestamp, signature=forged), {})


@pytest.mark.parametrize("missing", ["signature", "timestamp", "token"])
def test_mailgun_receiver_missing_field_raises_verification_error(
    missing: str,
) -> None:
    """A body without a required field raises the typed verification error."""
    include = tuple(
        field for field in ("signature", "timestamp", "token") if field != missing
    )

    with patch(
        "amail.providers.mailgun.receiver.get_mailgun_settings",
        return_value=_settings(),
    ):
        receiver = MailgunReceiver(sender=_sender())

        with pytest.raises(WebhookVerificationError):
            receiver.handle(_body(include=include), {})


def test_mailgun_receiver_replayed_timestamp_raises_verification_error() -> None:
    """A correctly signed but 16-minute-old timestamp is rejected as a replay."""
    old = str(int(time.time()) - 16 * 60)

    with patch(
        "amail.providers.mailgun.receiver.get_mailgun_settings",
        return_value=_settings(),
    ):
        receiver = MailgunReceiver(sender=_sender())

        with pytest.raises(WebhookVerificationError):
            receiver.handle(_body(timestamp=old), {})


def test_mailgun_receiver_future_timestamp_raises_verification_error() -> None:
    """A timestamp more than five minutes ahead is rejected."""
    future = str(int(time.time()) + 6 * 60)

    with patch(
        "amail.providers.mailgun.receiver.get_mailgun_settings",
        return_value=_settings(),
    ):
        receiver = MailgunReceiver(sender=_sender())

        with pytest.raises(WebhookVerificationError):
            receiver.handle(_body(timestamp=future), {})


def test_mailgun_receiver_no_routing_targets_is_ignored() -> None:
    """A routed recipient with no forwards is ignored instead of sent."""
    sender = _sender()

    with (
        patch(
            "amail.providers.mailgun.receiver.get_mailgun_settings",
            return_value=_settings(),
        ),
        patch(
            "amail.providers.mailgun.receiver.load_routing_config",
            return_value=_routing(forwards=[]),
        ),
    ):
        receiver = MailgunReceiver(sender=sender)
        result = receiver.handle(_body(), {})

    assert result == {"status": "ignored", "reason": "no forward targets"}
    sender.send.assert_not_called()


def test_mailgun_receiver_missing_routing_config_is_an_error() -> None:
    """A missing routing contract reports an error instead of forwarding."""
    sender = _sender()

    with (
        patch(
            "amail.providers.mailgun.receiver.get_mailgun_settings",
            return_value=_settings(),
        ),
        patch(
            "amail.providers.mailgun.receiver.load_routing_config",
            return_value=None,
        ),
    ):
        receiver = MailgunReceiver(sender=sender)
        result = receiver.handle(_body(), {})

    assert result == {"status": "error", "reason": "routing config missing"}
    sender.send.assert_not_called()


def test_mailgun_receiver_prefers_html_body_over_plain() -> None:
    """The HTML body wins when both encodings are present."""
    sender = _sender()

    with (
        patch(
            "amail.providers.mailgun.receiver.get_mailgun_settings",
            return_value=_settings(),
        ),
        patch(
            "amail.providers.mailgun.receiver.load_routing_config",
            return_value=_routing(),
        ),
    ):
        receiver = MailgunReceiver(sender=sender)
        receiver.handle(_body(), {})

    call = sender.send.call_args
    assert call.kwargs["html"] == "<p>Rich body</p>"
    assert "text" not in call.kwargs


def test_mailgun_receiver_uses_plain_body_when_html_is_empty() -> None:
    """The plain body is forwarded when the HTML body is empty."""
    sender = _sender()

    with (
        patch(
            "amail.providers.mailgun.receiver.get_mailgun_settings",
            return_value=_settings(),
        ),
        patch(
            "amail.providers.mailgun.receiver.load_routing_config",
            return_value=_routing(),
        ),
    ):
        receiver = MailgunReceiver(sender=sender)
        receiver.handle(_body(extra={"body-html": ""}), {})

    call = sender.send.call_args
    assert call.kwargs["text"] == "Plain body"
    assert "html" not in call.kwargs


def test_mailgun_receiver_escapes_subject_in_forward_header() -> None:
    """User-controlled from and subject are escaped in the forward subject."""
    sender = _sender()
    body = _body(
        extra={
            "from": "<evil@example.com>",
            "subject": "Hi <script>",
        }
    )

    with (
        patch(
            "amail.providers.mailgun.receiver.get_mailgun_settings",
            return_value=_settings(),
        ),
        patch(
            "amail.providers.mailgun.receiver.load_routing_config",
            return_value=_routing(),
        ),
    ):
        receiver = MailgunReceiver(sender=sender)
        receiver.handle(body, {})

    call = sender.send.call_args
    assert call.kwargs["subject"] == (
        "FWD: Hi &lt;script&gt; (from: &lt;evil@example.com&gt;)"
    )


def test_mailgun_provider_injects_its_sender_into_receiver() -> None:
    """MailgunProvider passes the provider sender to its receiver."""
    with (
        patch("amail.providers.mailgun.provider.MailgunSender") as sender_cls,
        patch(
            "amail.providers.mailgun.receiver.get_mailgun_settings",
            return_value=_settings(),
        ),
        patch("amail.providers.mailgun.receiver.MailgunSender") as receiver_sender_cls,
    ):
        provider = MailgunProvider()

    assert isinstance(provider.receiver, MailgunReceiver)
    assert provider.receiver.sender is provider.sender
    assert provider.sender is sender_cls.return_value
    receiver_sender_cls.assert_not_called()
