"""
Outbound provider failover: try the primary sender, then the fallbacks.

Failover is outbound-only. Inbound mail cannot be split across providers because
MX records resolve to a single host, so receivers are never wrapped here.
"""

import uuid
from collections.abc import Callable, Sequence
from typing import Any

from amail.contracts.sender import EmailSender
from amail.exceptions import (
    EmailAuthError,
    EmailConnectionError,
    EmailError,
    EmailRateLimitError,
    EmailServerError,
)
from amail.logging_config import get_logger

log = get_logger(__name__)

FAILOVER_ERROR_TYPES = frozenset(
    {
        "quota_exceeded",
        "rate_limit",
        "authentication_error",
        "connection_error",
        "server_error",
    }
)
FAILOVER_STATUS_CODES = frozenset({401, 402, 403, 429})

_TYPED_ERRORS: tuple[tuple[type[EmailError], str], ...] = (
    (EmailAuthError, "authentication_error"),
    (EmailRateLimitError, "rate_limit"),
    (EmailConnectionError, "connection_error"),
    (EmailServerError, "server_error"),
)


def _error_type(error: Exception) -> str:
    """Return the most specific error type name for logging and classification."""
    for error_class, name in _TYPED_ERRORS:
        if isinstance(error, error_class):
            return name
    declared = getattr(error, "error_type", None)
    if isinstance(declared, str):
        return declared
    return type(error).__name__


def should_failover(error: Exception) -> bool:
    """
    Decide whether a provider failure should move the send to the next provider.

    Failover covers failures another provider can plausibly solve: exhausted
    quota, authentication, rate limiting, connectivity and server-side errors.
    Payload validation failures and unknown errors stay with the primary, so a
    fallback never hides a bug or duplicates a rejected send.

    Args:
        error: The exception raised by a provider's sender.

    Returns:
        ``True`` for the typed failover errors, the documented error types and
        status codes ``401``, ``402``, ``403``, ``429`` or ``>= 500``;
        ``False`` otherwise.

    """
    if isinstance(
        error,
        EmailRateLimitError | EmailAuthError | EmailConnectionError | EmailServerError,
    ):
        return True

    declared = getattr(error, "error_type", None)
    if isinstance(declared, str) and declared in FAILOVER_ERROR_TYPES:
        return True

    status_code = getattr(error, "status_code", None)
    if isinstance(status_code, int):
        if status_code in FAILOVER_STATUS_CODES:
            return True
        if status_code >= 500:
            return True

    return False


class FailoverSender:
    """
    Send through an ordered list of providers, failing over on typed errors.

    The first provider is the primary. A failover error moves the attempt to the
    next provider; a validation or unknown error is raised immediately, so a
    failure that another provider cannot fix never duplicates a send. When every
    provider fails, the last error is raised unchanged.

    The :class:`~amail.contracts.sender.EmailSender` protocol carries no
    ``request_id`` parameter, so each provider creates its own id. The failover
    layer logs one attempt id for every provider it visits, keeping the hops of a
    single send correlated without widening the contract.
    """

    def __init__(self, providers: Sequence[tuple[str, EmailSender]]) -> None:
        """
        Build the composite around an ordered provider list.

        Args:
            providers: ``(name, sender)`` pairs; the first one is the primary.

        Raises:
            ValueError: If ``providers`` is empty, because there is no primary.

        """
        if not providers:
            msg = "FailoverSender requires at least one provider"
            raise ValueError(msg)
        self._providers = list(providers)

    def send(
        self,
        to: list[str],
        subject: str,
        html: str | None = None,
        text: str | None = None,
        options: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Send once through each provider until one succeeds.

        Returns:
            The provider's result plus a ``provider`` key naming who sent it.

        Raises:
            Exception: The first non-failover error, or the last provider error
                when every provider fails.

        """
        request_id = str(uuid.uuid4())
        return self._run(
            request_id,
            lambda _index, sender: sender.send(
                to,
                subject,
                html=html,
                text=text,
                options=options,
            ),
        )

    def send_with_retry(
        self,
        to: list[str],
        subject: str,
        html: str | None = None,
        text: str | None = None,
        options: dict[str, Any] | None = None,
        max_attempts: int = 3,
    ) -> dict[str, Any]:
        """
        Send with the primary's retry budget and single tries on fallbacks.

        The primary receives ``max_attempts``. Each fallback receives
        ``max_attempts=1`` so the retry budgets are never multiplied across
        providers.

        Returns:
            The provider's result plus a ``provider`` key naming who sent it.

        Raises:
            Exception: The first non-failover error, or the last provider error
                when every provider fails.

        """
        request_id = str(uuid.uuid4())

        def call(index: int, sender: EmailSender) -> dict[str, Any]:
            return sender.send_with_retry(
                to,
                subject,
                html=html,
                text=text,
                options=options,
                max_attempts=max_attempts if index == 0 else 1,
            )

        return self._run(request_id, call)

    def _run(
        self,
        request_id: str,
        call: Callable[[int, EmailSender], dict[str, Any]],
    ) -> dict[str, Any]:
        """
        Apply ``call`` to the providers in order and annotate the winner.

        The final provider is handled outside the loop so its error surfaces
        directly as the last error; the loop only logs a hop when there is a
        next provider to try.
        """
        providers = self._providers
        *head, (last_name, last_sender) = providers

        for index, (name, sender) in enumerate(head):
            try:
                result = call(index, sender)
            except Exception as error:
                if not should_failover(error):
                    raise
                self._log_failover(
                    request_id,
                    name,
                    providers[index + 1][0],
                    error,
                )
                continue
            return {**result, "provider": name}

        result = call(len(head), last_sender)
        return {**result, "provider": last_name}

    def _log_failover(
        self,
        request_id: str,
        from_provider: str,
        to_provider: str,
        error: Exception,
    ) -> None:
        """Record one failover hop with the fields operators filter on."""
        log.warning(
            "email_failover",
            request_id=request_id,
            from_provider=from_provider,
            to_provider=to_provider,
            error_type=_error_type(error),
            status_code=getattr(error, "status_code", None),
        )
