"""Pydantic request and response schemas for the email API."""

from typing import Any

from pydantic import BaseModel, EmailStr, Field, model_validator

from amail.config import get_settings


class EmailRequest(BaseModel):
    """Payload for sending a single plain-text email."""

    to: EmailStr | list[EmailStr]
    subject: str
    body: str
    cc: list[EmailStr] | None = None
    bcc: list[EmailStr] | None = None
    reply_to: EmailStr | None = None
    from_email: EmailStr | None = None


class EmailResponse(BaseModel):
    """Result of a single email send attempt."""

    success: bool
    message: str
    email_id: str | None = None
    request_id: str | None = None
    to: str | None = None
    provider: str | None = Field(
        default=None,
        description=(
            "Provider that handled the send. Null when the sender does not "
            "report one, such as a plain provider without failover."
        ),
    )


class BatchEmailRequest(BaseModel):
    """Payload for sending multiple emails in one request."""

    emails: list[EmailRequest]
    parallel: bool = True
    continue_on_error: bool = True

    @model_validator(mode="after")
    def check_batch_size(self) -> "BatchEmailRequest":
        """Raise if emails list exceeds the configured max batch size."""
        settings = get_settings()
        max_size = settings.max_batch_size
        if len(self.emails) > max_size:
            raise ValueError(
                f"Batch size {len(self.emails)} exceeds maximum of {max_size}"
            )
        return self


class BatchReport(BaseModel):
    """Aggregated results of a batch email send."""

    total: int
    succeeded: int
    failed: int
    results: list[EmailResponse]
    forwarded_to_admin: bool = False
    admin_email: str | None = None


class WebhookPayload(BaseModel):
    """Payload delivered by the email provider webhook."""

    type: str
    data: dict[str, Any] = {}


class HealthResponse(BaseModel):
    """Service health check response."""

    status: str
    timestamp: str


class EmailHealthResponse(BaseModel):
    """Email provider health check response."""

    status: str
    latency_ms: float | None = None
    status_code: int | None = None
    resend_id: str | None = None
    test_email: str | None = None
    message: str | None = None
    error_category: str | None = None
    timestamp: str


class WebhookHealthResponse(BaseModel):
    """Webhook configuration health check response."""

    status: str
    webhook_secret_configured: bool
    routes_loaded: bool
    timestamp: str
