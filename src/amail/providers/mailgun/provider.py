"""Mailgun provider wiring the sender and receiver together."""

import time
from typing import Any

import httpx

from amail.config.routing import load_routing_config
from amail.logging_config import get_logger
from amail.providers.base import EmailProvider
from amail.providers.mailgun.receiver import MailgunReceiver
from amail.providers.mailgun.sender import MailgunSender
from amail.providers.mailgun.settings import get_mailgun_settings

log = get_logger(__name__)

AUTH_STATUS_CODES = (401, 403)
MAX_LOGGED_BODY_CHARS = 200


class MailgunProvider(EmailProvider):
    """
    Concrete email provider backed by the Mailgun API.

    The provider builds one sender and injects it into the receiver, so inbound
    forwarding uses the same configured sender as outbound sending. It owns the
    Mailgun-specific health probes: a domains lookup for connectivity and the
    ``MAILGUN_*`` settings for webhook readiness.
    """

    name = "mailgun"

    def __init__(self, client: httpx.Client | None = None) -> None:
        self.sender = MailgunSender()
        self.receiver = MailgunReceiver(sender=self.sender)
        self._client = client or httpx.Client(timeout=10)

    def check_health(self) -> dict[str, Any]:
        """
        Probe Mailgun connectivity by fetching the configured domain.

        The probe is skipped when no API key or domain is configured, because
        the request cannot succeed without both. Failures are reduced to a
        category and a sanitized message; response bodies and the API key are
        logged but never returned, so internals cannot reach the HTTP response.

        Returns:
            A mapping with ``status`` (``healthy`` or ``unhealthy``),
            ``latency_ms`` and ``status_code``. A failing probe also carries
            ``message`` and ``error_category``; a transport failure reports
            ``status_code`` as ``None``.

        """
        settings = get_mailgun_settings()
        if not settings.api_key or not settings.domain:
            return {
                "status": "unhealthy",
                "status_code": 503,
                "message": "No API key or domain configured",
            }

        url = f"{settings.base_url}/v3/domains/{settings.domain}"
        start_time = time.perf_counter()

        try:
            response = self._client.get(url, auth=("api", settings.api_key))
        except httpx.HTTPError as e:
            duration_ms = (time.perf_counter() - start_time) * 1000
            log.error(
                "provider_health_check_failure",
                duration_ms=round(duration_ms, 2),
                error_category="connection_error",
                error_message=str(e),
            )
            return {
                "status": "unhealthy",
                "latency_ms": round(duration_ms, 2),
                "status_code": None,
                "message": "Connection to Mailgun failed",
                "error_category": "connection_error",
            }

        duration_ms = (time.perf_counter() - start_time) * 1000
        latency_ms = round(duration_ms, 2)

        if response.status_code == 200:
            log.info("provider_health_check_success", duration_ms=latency_ms)
            return {
                "status": "healthy",
                "latency_ms": latency_ms,
                "status_code": 200,
            }

        category, status_code, message = self._classify(response)

        log.error(
            "provider_health_check_failure",
            duration_ms=latency_ms,
            status_code=response.status_code,
            error_category=category,
            error_message=response.text[:MAX_LOGGED_BODY_CHARS],
        )

        return {
            "status": "unhealthy",
            "latency_ms": latency_ms,
            "status_code": status_code,
            "message": message,
            "error_category": category,
        }

    def _classify(self, response: httpx.Response) -> tuple[str, int | None, str]:
        """Map a non-200 response to a category, status and sanitized message."""
        status_code = response.status_code

        if status_code in AUTH_STATUS_CODES:
            return "auth_error", 401, "Authentication failed — check API key"
        if status_code == 404:
            return "api_error", 404, "Mailgun domain not found"
        if status_code == 429:
            return "rate_limit", 429, "Mailgun rate limit exceeded"
        if status_code >= 500:
            return "api_error", 500, "Mailgun returned server error (500)"
        return (
            "api_error",
            status_code,
            f"Mailgun returned client error ({status_code})",
        )

    def webhook_status(self) -> dict[str, Any]:
        """
        Report whether the Mailgun webhook signing key and routes are ready.

        Returns:
            A mapping with ``webhook_secret_configured`` (from
            ``MAILGUN_WEBHOOK_SIGNING_KEY``) and ``routes_loaded`` (from the
            routing contract loader).

        """
        return {
            "webhook_secret_configured": bool(
                get_mailgun_settings().webhook_signing_key
            ),
            "routes_loaded": load_routing_config() is not None,
        }
