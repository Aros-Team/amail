"""Tests for the Mailgun outbound sender, settings and provider registration."""

import base64
from collections.abc import Callable
from unittest.mock import patch
from urllib.parse import parse_qs

import httpx
import pytest

from amail.config.routing import RoutingConfig
from amail.providers.mailgun.errors import (
    MailgunAPIError,
    MailgunConnectionError,
    MailgunRateLimitError,
    MailgunServerError,
)
from amail.providers.mailgun.provider import MailgunProvider
from amail.providers.mailgun.sender import MailgunSender
from amail.providers.mailgun.settings import MailgunSettings, get_mailgun_settings

Handler = Callable[[httpx.Request], httpx.Response]


def _make_sender(
    handler: Handler,
    *,
    api_key: str = "key-test",
    domain: str = "mg.example.com",
    region: str = "us",
) -> MailgunSender:
    """Build a sender with a mocked transport and fixed settings."""
    settings = MailgunSettings(
        _env_file=None,
        api_key=api_key,
        domain=domain,
        region=region,
    )
    client = httpx.Client(transport=httpx.MockTransport(handler))
    with patch(
        "amail.providers.mailgun.sender.get_mailgun_settings",
        return_value=settings,
    ):
        return MailgunSender(client=client)


def _form(request: httpx.Request) -> dict[str, list[str]]:
    """Decode a form-encoded request body into a field-to-values mapping."""
    return parse_qs(request.content.decode(), keep_blank_values=True)


def _routing(domain: str = "example.com") -> RoutingConfig:
    """Return a routing contract with the given sending domain."""
    return RoutingConfig(domain=domain)


def test_mailgun_settings_default_to_empty_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mailgun settings stay empty and US-based until the environment sets them."""
    monkeypatch.delenv("MAILGUN_API_KEY", raising=False)
    monkeypatch.delenv("MAILGUN_DOMAIN", raising=False)
    monkeypatch.delenv("MAILGUN_WEBHOOK_SIGNING_KEY", raising=False)
    monkeypatch.delenv("MAILGUN_REGION", raising=False)

    settings = MailgunSettings(_env_file=None)

    assert settings.api_key == ""
    assert settings.domain == ""
    assert settings.webhook_signing_key == ""
    assert settings.region == "us"
    assert settings.base_url == "https://api.mailgun.net"


def test_mailgun_settings_map_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    """The MAILGUN_* variables map to the documented settings fields."""
    monkeypatch.setenv("MAILGUN_API_KEY", "key-env")
    monkeypatch.setenv("MAILGUN_DOMAIN", "env.example.com")
    monkeypatch.setenv("MAILGUN_WEBHOOK_SIGNING_KEY", "signing-env")
    monkeypatch.setenv("MAILGUN_REGION", "eu")

    settings = MailgunSettings(_env_file=None)

    assert settings.api_key == "key-env"
    assert settings.domain == "env.example.com"
    assert settings.webhook_signing_key == "signing-env"
    assert settings.base_url == "https://api.eu.mailgun.net"


@pytest.mark.parametrize(
    ("region", "expected"),
    [
        ("us", "https://api.mailgun.net"),
        ("eu", "https://api.eu.mailgun.net"),
        ("EU", "https://api.eu.mailgun.net"),
        ("ap", "https://api.mailgun.net"),
    ],
)
def test_mailgun_settings_base_url_follows_region(region: str, expected: str) -> None:
    """Only the EU region switches host; any other value falls back to US."""
    settings = MailgunSettings(_env_file=None, region=region)

    assert settings.base_url == expected


def test_get_mailgun_settings_is_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    """The factory returns one cached instance until its cache is cleared."""
    monkeypatch.setenv("MAILGUN_API_KEY", "key-cache")
    get_mailgun_settings.cache_clear()
    try:
        first = get_mailgun_settings()
        second = get_mailgun_settings()
        assert first is second

        get_mailgun_settings.cache_clear()
        third = get_mailgun_settings()
    finally:
        get_mailgun_settings.cache_clear()

    assert third is not first


@pytest.mark.parametrize(
    ("region", "expected_url"),
    [
        ("us", "https://api.mailgun.net/v3/mg.example.com/messages"),
        ("eu", "https://api.eu.mailgun.net/v3/mg.example.com/messages"),
    ],
)
def test_send_posts_to_region_endpoint(region: str, expected_url: str) -> None:
    """Sending targets the region host and the configured domain."""
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"id": "<msg@mg>"})

    sender = _make_sender(handler, region=region)

    with patch(
        "amail.providers.mailgun.sender.load_routing_config",
        return_value=_routing(),
    ):
        sender.send(["to@example.com"], "Subject", text="Body")

    assert str(captured[0].url) == expected_url


def test_send_uses_basic_auth_with_api_key() -> None:
    """The request authenticates as the ``api`` user with the API key."""
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"id": "<msg@mg>"})

    sender = _make_sender(handler, api_key="key-secret")
    expected = base64.b64encode(b"api:key-secret").decode()

    with patch(
        "amail.providers.mailgun.sender.load_routing_config",
        return_value=_routing(),
    ):
        sender.send(["to@example.com"], "Subject", text="Body")

    assert captured[0].headers["authorization"] == f"Basic {expected}"


def test_send_text_only_omits_html_field() -> None:
    """A text-only email sends the from, to, subject and text fields."""
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"id": "<msg@mg>"})

    sender = _make_sender(handler)

    with patch(
        "amail.providers.mailgun.sender.load_routing_config",
        return_value=_routing(),
    ):
        sender.send(["a@example.com", "b@example.com"], "Hello", text="Plain body")

    form = _form(captured[0])
    assert form["from"] == ["noreply@example.com"]
    assert form["to"] == ["a@example.com", "b@example.com"]
    assert form["subject"] == ["Hello"]
    assert form["text"] == ["Plain body"]
    assert "html" not in form


def test_send_html_only_omits_text_field() -> None:
    """An HTML-only email sends the html field and no text field."""
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"id": "<msg@mg>"})

    sender = _make_sender(handler)

    with patch(
        "amail.providers.mailgun.sender.load_routing_config",
        return_value=_routing(),
    ):
        sender.send(["to@example.com"], "Hello", html="<p>Rich body</p>")

    form = _form(captured[0])
    assert form["html"] == ["<p>Rich body</p>"]
    assert "text" not in form


def test_send_maps_optional_headers_and_from_email() -> None:
    """cc, bcc, Reply-To and an explicit from_email reach the form payload."""
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"id": "<msg@mg>"})

    sender = _make_sender(handler)

    with patch(
        "amail.providers.mailgun.sender.load_routing_config",
        return_value=_routing(),
    ):
        sender.send(
            ["to@example.com"],
            "Hello",
            text="Body",
            options={
                "cc": ["cc@example.com"],
                "bcc": ["bcc@example.com"],
                "reply_to": "reply@example.com",
                "from_email": "sender@example.com",
            },
        )

    form = _form(captured[0])
    assert form["cc"] == ["cc@example.com"]
    assert form["bcc"] == ["bcc@example.com"]
    assert form["h:Reply-To"] == ["reply@example.com"]
    assert form["from"] == ["sender@example.com"]


def test_send_success_returns_id_and_request_id() -> None:
    """A queued response maps Mailgun's id into the contract result."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"id": "<20240101@mg.example.com>", "message": "Queued"},
        )

    sender = _make_sender(handler)

    with patch(
        "amail.providers.mailgun.sender.load_routing_config",
        return_value=_routing(),
    ):
        result = sender.send(
            ["to@example.com"],
            "Hello",
            text="Body",
            request_id="fixed-request-id",
        )

    assert result == {
        "id": "<20240101@mg.example.com>",
        "request_id": "fixed-request-id",
    }


@pytest.mark.parametrize(
    ("status", "expected_error", "expected_type"),
    [
        (401, MailgunAPIError, "authentication_error"),
        (403, MailgunAPIError, "authentication_error"),
        (429, MailgunRateLimitError, "rate_limit"),
        (500, MailgunServerError, "server_error"),
        (503, MailgunServerError, "server_error"),
        (400, MailgunAPIError, "validation_error"),
        (404, MailgunAPIError, "client_error"),
    ],
)
def test_send_maps_http_status_to_typed_error(
    status: int,
    expected_error: type[MailgunAPIError],
    expected_type: str,
) -> None:
    """Each HTTP failure class maps to its typed Mailgun error."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"message": "rejected"})

    sender = _make_sender(handler)

    with (
        patch(
            "amail.providers.mailgun.sender.load_routing_config",
            return_value=_routing(),
        ),
        pytest.raises(expected_error) as exc_info,
    ):
        sender.send(["to@example.com"], "Hello", text="Body")

    assert exc_info.value.status_code == status
    assert exc_info.value.error_type == expected_type


def test_send_maps_payment_required_to_quota_exceeded() -> None:
    """402 means the plan quota is exhausted, not a generic client error."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(402, json={"message": "Payment required"})

    sender = _make_sender(handler)

    with (
        patch(
            "amail.providers.mailgun.sender.load_routing_config",
            return_value=_routing(),
        ),
        pytest.raises(MailgunAPIError) as exc_info,
    ):
        sender.send(["to@example.com"], "Hello", text="Body")

    assert exc_info.value.status_code == 402
    assert exc_info.value.error_type == "quota_exceeded"


@pytest.mark.parametrize(
    "message",
    ["quota exceeded", "No credits remaining", "Plan limit reached"],
)
def test_send_maps_quota_language_on_403_to_quota_exceeded(message: str) -> None:
    """A quota-like 403 is a quota error; other 403s stay authentication."""
    error_text = {"message": message}

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json=error_text)

    sender = _make_sender(handler)

    with (
        patch(
            "amail.providers.mailgun.sender.load_routing_config",
            return_value=_routing(),
        ),
        pytest.raises(MailgunAPIError) as exc_info,
    ):
        sender.send(["to@example.com"], "Hello", text="Body")

    assert exc_info.value.status_code == 403
    assert exc_info.value.error_type == "quota_exceeded"


def test_send_maps_transport_failure_to_connection_error() -> None:
    """A transport-level httpx failure becomes a MailgunConnectionError."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    sender = _make_sender(handler)

    with (
        patch(
            "amail.providers.mailgun.sender.load_routing_config",
            return_value=_routing(),
        ),
        pytest.raises(MailgunConnectionError) as exc_info,
    ):
        sender.send(["to@example.com"], "Hello", text="Body")

    assert exc_info.value.status_code is None
    assert "connection refused" in exc_info.value.message


def test_send_with_retry_retries_retryable_failure() -> None:
    """A server failure is retried and the following success is returned."""
    attempts = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] == 1:
            return httpx.Response(503, json={"message": "unavailable"})
        return httpx.Response(200, json={"id": "<retried@mg>"})

    sender = _make_sender(handler)

    with patch(
        "amail.providers.mailgun.sender.load_routing_config",
        return_value=_routing(),
    ):
        result = sender.send_with_retry(
            ["to@example.com"],
            "Hello",
            text="Body",
            max_attempts=3,
        )

    assert attempts["count"] == 2
    assert result["id"] == "<retried@mg>"


def test_send_with_retry_does_not_retry_non_retryable_failure() -> None:
    """A client error surfaces immediately without another attempt."""
    attempts = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        return httpx.Response(400, json={"message": "bad request"})

    sender = _make_sender(handler)

    with (
        patch(
            "amail.providers.mailgun.sender.load_routing_config",
            return_value=_routing(),
        ),
        pytest.raises(MailgunAPIError),
    ):
        sender.send_with_retry(["to@example.com"], "Hello", text="Body")

    assert attempts["count"] == 1


def test_mailgun_provider_is_registered() -> None:
    """Importing the package registers the provider under ``mailgun``."""
    from amail.providers import _provider_instance, get_provider
    from amail.providers.mailgun.receiver import MailgunReceiver

    _provider_instance.clear()
    try:
        provider = get_provider("mailgun")
    finally:
        _provider_instance.clear()

    assert isinstance(provider, MailgunProvider)
    assert provider.name == "mailgun"
    assert isinstance(provider.receiver, MailgunReceiver)
    assert provider.receiver.sender is provider.sender
