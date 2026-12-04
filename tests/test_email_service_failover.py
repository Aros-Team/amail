"""
Tests for wiring the email service to the failover sender.

The service keeps two injection points: the provider and the sender. An
explicit provider uses that provider's sender unless the sender is also given;
when neither is given the service resolves the provider once and asks the
registry for the failover-aware sender. The provider that handled a send is
reported per email, so batch results keep their per-email attribution.
"""

from collections.abc import Sequence
from typing import Any
from unittest.mock import MagicMock, patch

from amail.exceptions import EmailRateLimitError
from amail.models.schemas import BatchEmailRequest, EmailRequest, EmailResponse
from amail.providers import get_sender
from amail.providers.base import EmailProvider
from amail.providers.failover import FailoverSender
from amail.services.email_service import EmailService

OK = {"id": "email-1", "request_id": "request-1"}


class FakeSender:
    """Sender double that records calls and replays scripted outcomes."""

    def __init__(self, outcomes: Sequence[dict[str, Any] | Exception]) -> None:
        self._outcomes = list(outcomes)
        self.retry_calls = 0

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
        """Accept the failure-report call and replay the next outcome."""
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
        """Record the retry call and replay the next outcome."""
        self.retry_calls += 1
        return self._next()


class FakeProvider(EmailProvider):
    """Provider double exposing a name, a sender and no receiver."""

    def __init__(self, name: str, sender: FakeSender) -> None:
        self.name = name
        self.sender = sender
        self.receiver = None


def _request(to: str = "to@example.com") -> EmailRequest:
    """Build a minimal valid email request."""
    return EmailRequest(to=to, subject="Hello", body="Body")


# --- get_sender accepts an already-resolved provider -----------------------


def test_get_sender_uses_the_given_provider_without_resolving_again() -> None:
    """A given provider is the active one; the registry is not asked again."""
    sender = FakeSender([OK])
    provider = FakeProvider("mock", sender)

    with (
        patch("amail.providers.get_provider", side_effect=AssertionError("resolved")),
        patch(
            "amail.config.get_settings",
            return_value=MagicMock(fallback_providers=[]),
        ),
    ):
        resolved = get_sender(provider)

    assert resolved is sender


def test_get_sender_puts_the_given_provider_before_configured_fallbacks() -> None:
    """The given provider is primary and the settings fallbacks follow in order."""
    primary = FakeProvider("mock", FakeSender([EmailRateLimitError("slow")]))
    fallback = FakeProvider("backup", FakeSender([OK]))

    with (
        patch(
            "amail.providers.get_provider",
            side_effect=lambda name=None: fallback if name == "backup" else primary,
        ),
        patch(
            "amail.config.get_settings",
            return_value=MagicMock(fallback_providers=["backup"]),
        ),
    ):
        resolved = get_sender(primary)

    assert isinstance(resolved, FailoverSender)
    assert resolved.send(["to@example.com"], "Hello", text="Body") == {
        **OK,
        "provider": "backup",
    }


# --- EmailService wiring ---------------------------------------------------


def test_service_uses_the_sender_resolved_for_the_active_provider() -> None:
    """The service resolves the provider once and uses the sender for it."""
    provider = FakeProvider("mock", FakeSender([OK]))
    failover = FakeSender([{**OK, "provider": "mock"}])

    with (
        patch(
            "amail.services.email_service.get_provider",
            return_value=provider,
        ),
        patch(
            "amail.services.email_service.get_sender",
            return_value=failover,
        ) as sender_factory,
    ):
        service = EmailService()

    assert service.sender is failover
    sender_factory.assert_called_once_with(provider)
    response = service.send(_request())
    assert response.success is True
    assert response.provider == "mock"


def test_explicit_provider_keeps_using_its_own_sender() -> None:
    """An injected provider uses its sender, never a re-resolved active one."""
    sender = FakeSender([OK])
    provider = FakeProvider("mock", sender)

    with (
        patch("amail.services.email_service.get_provider") as active_provider,
        patch(
            "amail.config.get_settings",
            return_value=MagicMock(fallback_providers=[]),
        ),
    ):
        service = EmailService(provider=provider)

    active_provider.assert_not_called()
    assert service.sender is sender


def test_explicit_sender_wins_over_provider_and_resolved_sender() -> None:
    """An injected sender is authoritative; nothing else is consulted."""
    explicit = FakeSender([OK])
    provider = FakeProvider("mock", FakeSender([OK]))

    with patch("amail.services.email_service.get_sender") as sender_factory:
        service = EmailService(provider=provider, sender=explicit)

    sender_factory.assert_not_called()
    assert service.sender is explicit


# --- Provider attribution in responses -------------------------------------


def test_send_surfaces_the_provider_reported_by_the_sender() -> None:
    """A result carrying a provider name exposes it on the response."""
    sender = FakeSender([{**OK, "provider": "mailgun"}])
    service = EmailService(provider=FakeProvider("mock", sender))

    response = service.send(_request())

    assert response.success is True
    assert response.provider == "mailgun"


def test_send_leaves_provider_unset_when_the_sender_does_not_report_one() -> None:
    """A plain sender result has no provider key, so the response stays None."""
    sender = FakeSender([OK])
    service = EmailService(provider=FakeProvider("mock", sender))

    response = service.send(_request())

    assert response.success is True
    assert response.provider is None


# --- Batch attribution -----------------------------------------------------


def test_batch_results_keep_the_provider_that_handled_each_email() -> None:
    """Each email keeps its own attribution instead of a batch-wide provider."""
    sender = FakeSender(
        [
            {**OK, "provider": "mock"},
            {**OK, "provider": "backup"},
        ]
    )
    service = EmailService(provider=FakeProvider("mock", sender))
    request = BatchEmailRequest(
        emails=[_request("a@example.com"), _request("b@example.com")],
        continue_on_error=True,
    )

    report = service.send_batch(request)

    assert [result.provider for result in report.results] == ["mock", "backup"]
    assert report.succeeded == 2
    assert report.failed == 0


def test_batch_stops_on_first_failure_and_leaves_its_provider_unset() -> None:
    """continue_on_error=False keeps the existing stop-at-first-failure contract."""
    sender = FakeSender(
        [
            {**OK, "provider": "mock"},
            RuntimeError("provider down"),
        ]
    )
    service = EmailService(provider=FakeProvider("mock", sender))
    request = BatchEmailRequest(
        emails=[_request("a@example.com"), _request("b@example.com")],
        continue_on_error=False,
    )

    report = service.send_batch(request)

    assert sender.retry_calls == 2
    assert report.total == 2
    assert report.succeeded == 1
    assert report.failed == 1
    assert report.results[1].success is False
    assert report.results[1].provider is None
    assert report.results[0].provider == "mock"


def test_batch_failure_report_includes_the_provider_column() -> None:
    """The HTML failure report shows a Provider column, N/A when unreported."""
    from amail.services.batch_reporter import build_failure_report

    failed = EmailResponse(success=False, message="Error", to="a@example.com")

    html = build_failure_report([failed])

    assert "<th>Provider</th>" in html
    assert "<td>N/A</td>" in html


def test_batch_failure_report_escapes_the_provider_name() -> None:
    """A hostile provider name is escaped like every other report field."""
    from amail.services.batch_reporter import build_failure_report

    failed = EmailResponse(
        success=False,
        message="Error",
        to="a@example.com",
        provider="<script>x</script>",
    )

    html = build_failure_report([failed])

    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_send_failure_does_not_invent_a_provider() -> None:
    """A raised send has no result, so the failure response reports no provider."""
    sender = FakeSender([RuntimeError("down")])
    service = EmailService(provider=FakeProvider("mock", sender))

    response = service.send(_request())

    assert response.success is False
    assert response.message == "down"
    assert response.provider is None
