"""Tests for provider-owned health reporting and error mapping."""

import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from amail.config.routing import RoutingConfig
from amail.providers.resend.provider import ResendProvider


class _StatusError(Exception):
    """Exception carrying an HTTP status code, mimicking Resend SDK errors."""

    def __init__(self, message: str, status_code: int) -> None:
        """Initialize the error with a message and HTTP status code."""
        super().__init__(message)
        self.status_code = status_code


def _settings(
    api_key: str = "re_test_key", webhook_secret: str = ""
) -> SimpleNamespace:
    """Build the subset of Resend settings the Resend provider reads."""
    return SimpleNamespace(
        api_key=api_key,
        webhook_secret=webhook_secret,
    )


def _make_provider(api_key: str = "re_test_key") -> ResendProvider:
    """Build a ResendProvider without touching the real settings."""
    with (
        patch(
            "amail.providers.resend.sender.get_resend_settings",
            return_value=_settings(api_key),
        ),
        patch(
            "amail.providers.resend.receiver.get_resend_settings",
            return_value=_settings(api_key),
        ),
    ):
        return ResendProvider()


def _check_health_failure(exc: Exception) -> dict[str, Any]:
    """Run the provider health probe with the SDK raising *exc*."""
    with (
        patch(
            "amail.providers.resend.provider.get_resend_settings",
            return_value=_settings(),
        ),
        patch("resend.Domains.list", side_effect=exc),
    ):
        return _make_provider().check_health()


# --- check_health: success and configuration ---


def test_check_health_reports_healthy_with_latency_and_status() -> None:
    """A successful Domains.list call reports healthy with measured latency."""
    with (
        patch(
            "amail.providers.resend.provider.get_resend_settings",
            return_value=_settings(),
        ),
        patch("resend.Domains.list", return_value={"data": []}) as domains_list,
    ):
        result = _make_provider().check_health()

    assert result["status"] == "healthy"
    assert result["status_code"] == 200
    assert isinstance(result["latency_ms"], float)
    assert result["latency_ms"] >= 0.0
    assert "message" not in result
    assert "error_category" not in result
    domains_list.assert_called_once_with()


def test_check_health_missing_api_key_returns_503_without_probing() -> None:
    """An empty API key reports unhealthy and never calls the SDK."""
    with (
        patch(
            "amail.providers.resend.provider.get_resend_settings",
            return_value=_settings(api_key=""),
        ),
        patch("resend.Domains.list") as domains_list,
    ):
        result = _make_provider(api_key="").check_health()

    assert result["status"] == "unhealthy"
    assert result["status_code"] == 503
    assert result["message"] == "No API key configured"
    assert "latency_ms" not in result
    assert "error_category" not in result
    domains_list.assert_not_called()


# --- check_health: SDK error classification ---


def test_check_health_auth_error_returns_auth_error_category() -> None:
    """Auth-related exceptions map to auth_error with a sanitized message."""
    result = _check_health_failure(_StatusError("Unauthorized: invalid api key", 401))

    assert result["status"] == "unhealthy"
    assert result["status_code"] == 401
    assert result["error_category"] == "auth_error"
    assert result["message"] == "Authentication failed — check API key"


def test_check_health_connection_error_returns_connection_error_category() -> None:
    """Connection failures map to connection_error without a status code."""
    result = _check_health_failure(ConnectionError("Connection refused"))

    assert result["status"] == "unhealthy"
    assert result["status_code"] is None
    assert result["error_category"] == "connection_error"
    assert result["message"] == "Connection to provider failed"


def test_check_health_server_error_returns_api_error_category() -> None:
    """Server-side exceptions (5xx) map to api_error with the status code."""
    result = _check_health_failure(_StatusError("Internal Server Error", 500))

    assert result["status"] == "unhealthy"
    assert result["status_code"] == 500
    assert result["error_category"] == "api_error"
    assert result["message"] == "Provider returned server error (500)"


def test_check_health_client_error_returns_api_error_category() -> None:
    """Client-side exceptions (4xx) map to api_error with the status code."""
    result = _check_health_failure(_StatusError("Teapot", 418))

    assert result["status"] == "unhealthy"
    assert result["status_code"] == 418
    assert result["error_category"] == "api_error"
    assert result["message"] == "Provider returned client error (418)"


def test_check_health_unknown_error_returns_unknown_category() -> None:
    """Unrecognized exceptions map to unknown with a generic message."""
    result = _check_health_failure(RuntimeError("Something broke"))

    assert result["status"] == "unhealthy"
    assert result["status_code"] is None
    assert result["error_category"] == "unknown"
    assert result["message"] == "Provider health check failed"


def test_check_health_error_result_hides_raw_exception_details() -> None:
    """Raw SDK internals (API keys, stack details) must never leak."""
    result = _check_health_failure(Exception("Internal SDK details: key=sk-abc123"))

    raw = json.dumps(result)
    assert "sk-abc123" not in raw
    assert "Internal SDK details" not in raw


# --- webhook_status ---


def test_webhook_status_configured_secret_and_routes() -> None:
    """A secret plus a routing contract reports both flags as true."""
    with (
        patch(
            "amail.providers.resend.provider.get_resend_settings",
            return_value=_settings(webhook_secret="whsec_test"),
        ),
        patch(
            "amail.providers.resend.provider.load_routing_config",
            return_value=RoutingConfig(domain="example.com"),
        ),
    ):
        result = _make_provider().webhook_status()

    assert result == {
        "webhook_secret_configured": True,
        "routes_loaded": True,
    }


def test_webhook_status_missing_secret() -> None:
    """An absent secret reports webhook_secret_configured as false."""
    with (
        patch(
            "amail.providers.resend.provider.get_resend_settings",
            return_value=_settings(webhook_secret=""),
        ),
        patch(
            "amail.providers.resend.provider.load_routing_config",
            return_value=RoutingConfig(domain="example.com"),
        ),
    ):
        result = _make_provider().webhook_status()

    assert result == {
        "webhook_secret_configured": False,
        "routes_loaded": True,
    }


def test_webhook_status_missing_routes() -> None:
    """An absent routing contract reports routes_loaded as false."""
    with (
        patch(
            "amail.providers.resend.provider.get_resend_settings",
            return_value=_settings(webhook_secret="whsec_test"),
        ),
        patch(
            "amail.providers.resend.provider.load_routing_config",
            return_value=None,
        ),
    ):
        result = _make_provider().webhook_status()

    assert result == {
        "webhook_secret_configured": True,
        "routes_loaded": False,
    }
