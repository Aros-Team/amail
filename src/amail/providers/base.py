"""Base class for email providers."""

from abc import ABC
from typing import Any

from amail.contracts.receiver import EmailReceiver
from amail.contracts.sender import EmailSender


class EmailProvider(ABC):
    """
    Base class exposing a sender, an optional receiver and health reporting.

    A provider must set :attr:`name` and :attr:`sender`. The health methods have
    safe defaults so a provider without a probe or a webhook stays usable; a
    provider with real infrastructure overrides them.
    """

    name: str
    sender: EmailSender
    receiver: EmailReceiver | None = None

    def check_health(self) -> dict[str, Any]:
        """
        Report the provider's connectivity.

        Returns:
            A mapping with ``status`` (``healthy`` or ``unhealthy``),
            ``latency_ms`` and ``status_code``; a failing provider also returns
            ``message`` and ``error_category``. The base implementation reports
            healthy without probing.

        """
        return {
            "status": "healthy",
            "latency_ms": 0.0,
            "status_code": 200,
        }

    def webhook_status(self) -> dict[str, Any]:
        """
        Report the provider's inbound webhook readiness.

        Returns:
            A mapping with ``webhook_secret_configured`` and ``routes_loaded``.
            The base implementation reports neither, because a provider without
            an inbound webhook has nothing to configure.

        """
        return {
            "webhook_secret_configured": False,
            "routes_loaded": False,
        }
