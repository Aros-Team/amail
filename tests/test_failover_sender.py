"""Tests for the outbound failover sender and its failure classification."""

from collections.abc import Sequence
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from amail.exceptions import (
    EmailAuthError,
    EmailConnectionError,
    EmailError,
    EmailRateLimitError,
    EmailServerError,
    EmailValidationError,
)
from amail.providers import get_sender
from amail.providers.failover import FailoverSender, should_failover
from amail.providers.resend.errors import (
    ResendAPIError,
    ResendConnectionError,
    ResendServerError,
)

OK = {"id": "email-1", "request_id": "request-1"}


class FakeSender:
    """Sender double that records calls and replays scripted outcomes."""

    def __init__(
        self,
        name: str,
        outcomes: Sequence[dict[str, Any] | Exception],
    ) -> None:
        self.name = name
        self._outcomes = list(outcomes)
        self.send_calls = 0
        self.retry_calls = 0
        self.max_attempts_seen: list[int] = []

    def _next(self) -> dict[str, Any]:
        """Return the next scripted outcome, raising it when it is an error."""
        outcome = (
            self._outcomes.pop(0) if len(self._outcomes) > 1 else self._outcomes[0]
        )
        if isinstance(outcome, Exception):
            raise outcome
        return dict(outcome)

    def send(
        self,
        to: list[str],
        subject: str,
        html: str | None = None,
        text: str | None = None,
        options: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Record the call and replay the next outcome."""
        self.send_calls += 1
        return self._next()

    def send_with_retry(
        self,
        to: list[str],
        subject: str,
        html: str | None = None,
        text: str | None = None,
        options: dict[str, Any] | None = None,
        max_attempts: int = 3,
    ) -> dict[str, Any]:
        """Record the retry call, its attempt budget and replay the outcome."""
        self.retry_calls += 1
        self.max_attempts_seen.append(max_attempts)
        return self._next()


class FakeProvider:
    """Provider double exposing a name and a sender."""

    def __init__(self, name: str, sender: FakeSender) -> None:
        self.name = name
        self.sender = sender


def _send(sender: FailoverSender) -> dict[str, Any]:
    """Send one email through the failover sender under test."""
    return sender.send(["to@example.com"], "Hello", text="Body")


@pytest.mark.parametrize(
    ("label", "error"),
    [
        ("quota", ResendAPIError("quota exceeded", 402, "quota_exceeded")),
        ("auth", EmailAuthError("bad key", 401)),
        ("rate_limit", EmailRateLimitError("slow down")),
        ("connection", EmailConnectionError("connection refused")),
        ("server", EmailServerError("unavailable", 503)),
    ],
)
def test_send_fails_over_on_retryable_trigger(label: str, error: Exception) -> None:
    """Each typed trigger routes the send to the fallback provider."""
    primary = FakeSender("primary", [error])
    fallback = FakeSender("fallback", [OK])
    sender = FailoverSender([("primary", primary), ("fallback", fallback)])

    result = _send(sender)

    assert primary.send_calls == 1
    assert fallback.send_calls == 1
    assert result == {**OK, "provider": "fallback"}, label


def test_send_returns_primary_result_when_it_succeeds() -> None:
    """A healthy primary is used once and the fallback is never called."""
    primary = FakeSender("primary", [OK])
    fallback = FakeSender("fallback", [OK])
    sender = FailoverSender([("primary", primary), ("fallback", fallback)])

    result = _send(sender)

    assert primary.send_calls == 1
    assert fallback.send_calls == 0
    assert result == {**OK, "provider": "primary"}


def test_send_does_not_fail_over_on_validation_error() -> None:
    """A validation error is not a failover trigger and is raised as-is."""
    error = EmailValidationError("invalid recipient", 422)
    primary = FakeSender("primary", [error])
    fallback = FakeSender("fallback", [OK])
    sender = FailoverSender([("primary", primary), ("fallback", fallback)])

    with pytest.raises(EmailValidationError) as exc_info:
        _send(sender)

    assert exc_info.value is error
    assert fallback.send_calls == 0


def test_send_fails_over_on_resend_connection_error() -> None:
    """A real Resend transport failure moves the send to the fallback provider."""
    primary = FakeSender("primary", [ResendConnectionError("timeout")])
    fallback = FakeSender("fallback", [OK])
    sender = FailoverSender([("primary", primary), ("fallback", fallback)])

    result = _send(sender)

    assert primary.send_calls == 1
    assert fallback.send_calls == 1
    assert result == {**OK, "provider": "fallback"}


def test_send_visits_three_providers_in_order_and_raises_last_error() -> None:
    """With three providers the order holds and the final error surfaces."""
    rate_limit = EmailRateLimitError("slow down")
    auth = EmailAuthError("bad key", 401)
    server = EmailServerError("unavailable", 503)
    first = FakeSender("first", [rate_limit])
    second = FakeSender("second", [auth])
    third = FakeSender("third", [server])
    sender = FailoverSender([("first", first), ("second", second), ("third", third)])

    with pytest.raises(EmailServerError) as exc_info:
        _send(sender)

    assert exc_info.value is server
    assert first.send_calls == 1
    assert second.send_calls == 1
    assert third.send_calls == 1


def test_failover_sender_rejects_an_empty_provider_list() -> None:
    """A composite without providers has no primary and cannot exist."""
    with pytest.raises(ValueError, match="at least one provider"):
        FailoverSender([])


def test_send_with_retry_gives_primary_the_budget_and_fallbacks_one() -> None:
    """Only the primary retries; fallbacks get a single attempt."""
    primary = FakeSender("primary", [EmailRateLimitError("slow down")])
    fallback = FakeSender("fallback", [OK])
    sender = FailoverSender([("primary", primary), ("fallback", fallback)])

    result = sender.send_with_retry(
        ["to@example.com"], "Hello", text="Body", max_attempts=5
    )

    assert primary.max_attempts_seen == [5]
    assert fallback.max_attempts_seen == [1]
    assert result == {**OK, "provider": "fallback"}


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (EmailRateLimitError("slow"), True),
        (EmailAuthError("auth"), True),
        (EmailConnectionError("down"), True),
        (EmailServerError("boom"), True),
        (ResendAPIError("quota", 402, "quota_exceeded"), True),
        (ResendConnectionError("timeout"), True),
        (ResendServerError("boom", 503), True),
        (EmailError("auth", 401), True),
        (EmailError("forbidden", 403), True),
        (EmailError("unavailable", 502), True),
        (EmailValidationError("bad", 400), False),
        (EmailValidationError("bad", 422), False),
        (EmailError("unknown failure"), False),
        (EmailError("unknown failure", 404), False),
    ],
)
def test_should_failover_classifies_typed_and_status_errors(
    error: Exception, expected: bool
) -> None:
    """Typed errors, failover error types and failover statuses are accepted."""
    assert should_failover(error) is expected


def test_resend_server_error_declares_server_error_type() -> None:
    """A Resend server failure fails over and declares the server error type."""
    error = ResendServerError("boom", 503)

    assert should_failover(error) is True
    assert error.error_type == "server_error"


def test_get_sender_returns_the_plain_sender_without_fallbacks() -> None:
    """No fallback configuration keeps the active provider's sender unchanged."""
    primary = FakeProvider("resend", FakeSender("resend", [OK]))
    settings = MagicMock(fallback_providers=[])

    with (
        patch("amail.providers.get_provider", return_value=primary),
        patch("amail.config.get_settings", return_value=settings),
    ):
        sender = get_sender()

    assert sender is primary.sender


def test_get_sender_wraps_configured_fallbacks_in_order() -> None:
    """Configured fallbacks produce a composite that visits them in order."""
    primary = FakeProvider(
        "resend", FakeSender("resend", [EmailRateLimitError("slow")])
    )
    secondary = FakeProvider(
        "mailgun", FakeSender("mailgun", [EmailAuthError("auth", 401)])
    )
    tertiary = FakeProvider("postmark", FakeSender("postmark", [OK]))
    providers = {"resend": primary, "mailgun": secondary, "postmark": tertiary}
    settings = MagicMock(fallback_providers=["mailgun", "postmark"])

    def lookup(name: str | None = None) -> FakeProvider:
        return providers[name or "resend"]

    with (
        patch("amail.providers.get_provider", side_effect=lookup),
        patch("amail.config.get_settings", return_value=settings),
    ):
        sender = get_sender()

    assert isinstance(sender, FailoverSender)
    result = sender.send(["to@example.com"], "Hello", text="Body")
    assert result == {**OK, "provider": "postmark"}
    assert primary.sender.send_calls == 1
    assert secondary.sender.send_calls == 1
    assert tertiary.sender.send_calls == 1


def test_get_sender_does_not_swallow_unknown_fallback_names() -> None:
    """An unknown fallback provider name surfaces the registry ValueError."""

    def lookup(name: str | None = None) -> FakeProvider:
        if name == "unknown":
            raise ValueError("Unknown provider: unknown")
        return FakeProvider("resend", FakeSender("resend", [OK]))

    settings = MagicMock(fallback_providers=["unknown"])

    with (
        patch("amail.providers.get_provider", side_effect=lookup),
        patch("amail.config.get_settings", return_value=settings),
        pytest.raises(ValueError, match="Unknown provider"),
    ):
        get_sender()
