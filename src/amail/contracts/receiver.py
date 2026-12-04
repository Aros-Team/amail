"""Email receiving contract."""

from collections.abc import Mapping
from typing import Any, Protocol


class WebhookVerificationError(Exception):
    """
    Raised when an inbound webhook cannot be verified or decoded.

    Receivers raise it for a missing or invalid signature, an unsupported
    transport, or a body that does not parse. The API layer maps it to a
    ``400`` response instead of leaking provider SDK exceptions.
    """


class EmailReceiver(Protocol):
    """Protocol for email receiving implementations."""

    def handle(self, raw_body: bytes, headers: Mapping[str, str]) -> dict[str, Any]:
        """
        Verify and process a raw inbound webhook request.

        The provider owns its transport: it checks the signature, timestamp and
        encoding, then parses the body before delegating to :meth:`receive`.

        Args:
            raw_body: The unparsed request body.
            headers: The transport headers. Providers match names
                case-insensitively.

        Returns:
            The processing outcome, normally a dictionary with a ``status``
            key.

        Raises:
            WebhookVerificationError: If the transport cannot be verified or the
                body cannot be decoded.

        """
        ...

    def receive(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Process an inbound email event and return the outcome."""
        ...
