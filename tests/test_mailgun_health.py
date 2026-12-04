"""Tests for the Mailgun provider health probe and webhook readiness."""

import base64
import json
from collections.abc import Callable
from typing import Any
from unittest.mock import patch

import httpx
import pytest

from amail.config.routing import RoutingConfig
from amail.providers.mailgun.provider import MailgunProvider
from amail.providers.mailgun.settings import MailgunSettings

Handler = Callable[[httpx.Request], httpx.Response]


def _settings(
    *,
    api_key: str = "key-test",
    domain: str = "mg.example.com",
    webhook_signing_key: str = "",
    region: str = "us",
) -> MailgunSettings:
    """Build Mailgun settings without reading the environment file."""
    return MailgunSettings(
        _env_file=None,
        api_key=api_key,
        domain=domain,
        webhook_signing_key=webhook_signing_key,
        region=region,
    )


def _make_provider(
    handler: Handler,
    *,
    api_key: str = "key-test",
    domain: str = "mg.example.com",
) -> MailgunProvider:
    """Build a provider whose probe uses an injected mock transport."""
    client = httpx.Client(transport=httpx.MockTransport(handler))
    with (
        patch(
            "amail.providers.mailgun.sender.get_mailgun_settings",
            return_value=_settings(api_key=api_key, domain=domain),
        ),
        patch(
            "amail.providers.mailgun.receiver.get_mailgun_settings",
            return_value=_settings(api_key=api_key, domain=domain),
        ),
    ):
        return MailgunProvider(client=client)


def _check_health(
    handler: Handler,
    *,
    api_key: str = "key-test",
    domain: str = "mg.example.com",
) -> dict[str, Any]:
    """Run the provider health probe against the mocked transport."""
    provider = _make_provider(handler, api_key=api_key, domain=domain)
    with patch(
        "amail.providers.mailgun.provider.get_mailgun_settings",
        return_value=_settings(api_key=api_key, domain=domain),
    ):
        return provider.check_health()


def _webhook_status(
    *,
    webhook_signing_key: str,
    routing: RoutingConfig | None,
) -> dict[str, Any]:
    """Run the webhook readiness report with fixed settings and routing."""
    provider = _make_provider(lambda request: httpx.Response(200))
    with (
        patch(
            "amail.providers.mailgun.provider.get_mailgun_settings",
            return_value=_settings(webhook_signing_key=webhook_signing_key),
        ),
        patch(
            "amail.providers.mailgun.provider.load_routing_config",
            return_value=routing,
        ),
    ):
        return provider.webhook_status()


# --- check_health: success and configuration ---


def test_check_health_healthy_reports_exact_contract() -> None:
    """A 200 from the domains endpoint reports the healthy contract keys."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"domain": {"state": "active"}})

    result = _check_health(handler)

    assert set(result) == {"status", "latency_ms", "status_code"}
    assert result["status"] == "healthy"
    assert result["status_code"] == 200
    assert isinstance(result["latency_ms"], float)
    assert result["latency_ms"] >= 0.0


@pytest.mark.parametrize(
    ("api_key", "domain"),
    [
        ("", "mg.example.com"),
        ("key-test", ""),
    ],
)
def test_check_health_missing_config_reports_503_without_probing(
    api_key: str,
    domain: str,
) -> None:
    """An empty API key or domain skips the probe and reports unhealthy."""
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(200)

    result = _check_health(handler, api_key=api_key, domain=domain)

    assert result == {
        "status": "unhealthy",
        "status_code": 503,
        "message": "No API key or domain configured",
    }
    assert calls["count"] == 0


# --- check_health: HTTP error classification ---


@pytest.mark.parametrize("status", [401, 403])
def test_check_health_auth_rejection_reports_auth_error(status: int) -> None:
    """A 401 or 403 maps to auth_error with a sanitized message."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"message": "Forbidden"})

    result = _check_health(handler)

    assert set(result) == {
        "status",
        "latency_ms",
        "status_code",
        "message",
        "error_category",
    }
    assert result["status"] == "unhealthy"
    assert result["status_code"] == 401
    assert result["error_category"] == "auth_error"
    assert result["message"] == "Authentication failed — check API key"


def test_check_health_domain_not_found_reports_api_error() -> None:
    """A 404 means the configured domain is not visible to the API key."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"message": "Not Found"})

    result = _check_health(handler)

    assert result["status"] == "unhealthy"
    assert result["status_code"] == 404
    assert result["error_category"] == "api_error"
    assert result["message"] == "Mailgun domain not found"


def test_check_health_rate_limit_reports_rate_limit_category() -> None:
    """A 429 reports rate_limit with the provider status."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"message": "Too Many Requests"})

    result = _check_health(handler)

    assert result["status"] == "unhealthy"
    assert result["status_code"] == 429
    assert result["error_category"] == "rate_limit"
    assert result["message"] == "Mailgun rate limit exceeded"


@pytest.mark.parametrize("status", [500, 503])
def test_check_health_server_failure_reports_api_error(status: int) -> None:
    """Any 5xx reports api_error with a normalized 500 status."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"message": "Internal error"})

    result = _check_health(handler)

    assert result["status"] == "unhealthy"
    assert result["status_code"] == 500
    assert result["error_category"] == "api_error"
    assert result["message"] == "Mailgun returned server error (500)"


def test_check_health_other_client_error_reports_its_status() -> None:
    """An unclassified 4xx reports api_error with the actual status."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(418, json={"message": "Teapot"})

    result = _check_health(handler)

    assert result["status"] == "unhealthy"
    assert result["status_code"] == 418
    assert result["error_category"] == "api_error"
    assert result["message"] == "Mailgun returned client error (418)"


def test_check_health_transport_failure_reports_connection_error() -> None:
    """A transport-level failure reports connection_error without a status."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    result = _check_health(handler)

    assert result["status"] == "unhealthy"
    assert result["status_code"] is None
    assert result["error_category"] == "connection_error"
    assert result["message"] == "Connection to Mailgun failed"
    assert isinstance(result["latency_ms"], float)


def test_check_health_failure_hides_response_body() -> None:
    """A response body carrying internals never reaches the health payload."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            500,
            json={"message": "backend key-super-secret exploded"},
        )

    result = _check_health(handler)

    rendered = json.dumps(result)
    assert "key-super-secret" not in rendered
    assert "backend" not in rendered


# --- injected client ---


def test_check_health_uses_injected_client_and_basic_auth() -> None:
    """The probe targets the domains endpoint as the ``api`` user."""
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"domain": {}})

    _check_health(handler, api_key="key-secret", domain="mg.example.com")

    assert len(captured) == 1
    assert captured[0].method == "GET"
    assert str(captured[0].url) == "https://api.mailgun.net/v3/domains/mg.example.com"
    expected = base64.b64encode(b"api:key-secret").decode()
    assert captured[0].headers["authorization"] == f"Basic {expected}"


# --- webhook_status ---


@pytest.mark.parametrize(
    ("webhook_signing_key", "routing", "expected"),
    [
        (
            "signing-secret",
            RoutingConfig(domain="example.com"),
            {"webhook_secret_configured": True, "routes_loaded": True},
        ),
        (
            "",
            RoutingConfig(domain="example.com"),
            {"webhook_secret_configured": False, "routes_loaded": True},
        ),
        (
            "signing-secret",
            None,
            {"webhook_secret_configured": True, "routes_loaded": False},
        ),
        (
            "",
            None,
            {"webhook_secret_configured": False, "routes_loaded": False},
        ),
    ],
)
def test_webhook_status_reports_secret_and_routes(
    webhook_signing_key: str,
    routing: RoutingConfig | None,
    expected: dict[str, bool],
) -> None:
    """The webhook status reflects the signing key and routing contract."""
    result = _webhook_status(
        webhook_signing_key=webhook_signing_key,
        routing=routing,
    )

    assert result == expected
