"""Resend provider wiring sender and receiver together."""

import time
from typing import Any

import resend

from amail.config.routing import load_routing_config
from amail.logging_config import get_logger
from amail.providers.base import EmailProvider
from amail.providers.resend.receiver import ResendReceiver
from amail.providers.resend.sender import ResendSender
from amail.providers.resend.settings import get_resend_settings

log = get_logger(__name__)


def _classify_error(e: Exception) -> tuple[str, str, int | None]:
    """Classify an exception into a category with sanitized message."""
    error_msg = str(e).lower()
    status_code = getattr(e, "status_code", None)

    # Auth errors
    if (
        status_code == 401
        or "unauthorized" in error_msg
        or "api key" in error_msg
        or "401" in str(e)
    ):
        return "auth_error", "Authentication failed — check API key", status_code or 401

    # Connection errors
    if any(
        x in error_msg
        for x in ["connection", "timeout", "network", "dns", "refused", "ssl", "tls"]
    ):
        return "connection_error", "Connection to provider failed", None

    # Server/client errors with status code
    if status_code is not None:
        if status_code >= 500:
            return (
                "api_error",
                f"Provider returned server error ({status_code})",
                status_code,
            )
        if status_code >= 400:
            return (
                "api_error",
                f"Provider returned client error ({status_code})",
                status_code,
            )

    return "unknown", "Provider health check failed", status_code


class ResendProvider(EmailProvider):
    """
    Concrete email provider backed by the Resend API.

    The provider builds one sender and injects it into the receiver, so inbound
    forwarding uses the same configured sender as outbound sending. It owns the
    Resend-specific health probes: a Domains.list call for connectivity and the
    ``RESEND_*`` settings for webhook readiness.
    """

    name = "resend"

    def __init__(self) -> None:
        self.sender = ResendSender()
        self.receiver = ResendReceiver(sender=self.sender)

    def check_health(self) -> dict[str, Any]:
        """
        Probe Resend connectivity by listing domains.

        The probe is skipped when no API key is configured. SDK failures are
        reduced to a category and a sanitized message, so credentials and stack
        details never reach the HTTP response.

        Returns:
            A mapping with ``status``, ``latency_ms`` and ``status_code``. On
            failure it also carries ``message`` and ``error_category``.

        """
        settings = get_resend_settings()
        if not settings.api_key:
            return {
                "status": "unhealthy",
                "status_code": 503,
                "message": "No API key configured",
            }

        start_time = time.perf_counter()
        try:
            resend.Domains.list()
            duration_ms = (time.perf_counter() - start_time) * 1000

            log.info("provider_health_check_success", duration_ms=round(duration_ms, 2))

            return {
                "status": "healthy",
                "latency_ms": round(duration_ms, 2),
                "status_code": 200,
            }

        except Exception as e:
            duration_ms = (time.perf_counter() - start_time) * 1000
            category, message, status_code = _classify_error(e)

            log.error(
                "provider_health_check_failure",
                duration_ms=round(duration_ms, 2),
                error=str(e),
                error_category=category,
            )

            return {
                "status": "unhealthy",
                "latency_ms": round(duration_ms, 2),
                "status_code": status_code,
                "message": message,
                "error_category": category,
            }

    def webhook_status(self) -> dict[str, Any]:
        """
        Report whether the Resend webhook secret and routing contract are ready.

        Returns:
            A mapping with ``webhook_secret_configured`` (from
            ``RESEND_WEBHOOK_SECRET``) and ``routes_loaded`` (from the routing
            contract loader).

        """
        return {
            "webhook_secret_configured": bool(get_resend_settings().webhook_secret),
            "routes_loaded": load_routing_config() is not None,
        }
