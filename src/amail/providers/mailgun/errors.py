"""Typed errors raised by the Mailgun provider."""

from amail.exceptions import EmailError


class MailgunError(EmailError):
    """Base error for failures raised by the Mailgun provider."""

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        error_type: str = "unknown",
    ) -> None:
        self.error_type = error_type
        super().__init__(message, status_code)


class MailgunAPIError(MailgunError):
    """Error raised when Mailgun rejects or fails a request."""


class MailgunRateLimitError(MailgunAPIError):
    """Error raised when Mailgun rate limits the request."""

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        reset_at: int | None = None,
    ) -> None:
        self.reset_at = reset_at
        super().__init__(message, status_code, "rate_limit")


class MailgunServerError(MailgunAPIError):
    """Error raised when Mailgun reports a server-side failure."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message, status_code, "server_error")


class MailgunConnectionError(MailgunAPIError):
    """Error raised when the connection to Mailgun fails."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message, status_code, "connection_error")
