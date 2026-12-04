"""Email messaging API routes for the Amail service."""

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from amail.contracts.receiver import WebhookVerificationError
from amail.dependencies import rate_limit_dependency, require_api_key
from amail.logging_config import get_logger
from amail.middleware.rate_limit import get_rate_limiter
from amail.models.errors import ErrorDetail
from amail.models.schemas import (
    BatchEmailRequest,
    BatchReport,
    EmailRequest,
    EmailResponse,
)
from amail.providers import get_provider
from amail.services.email_service import EmailService

log = get_logger(__name__)

router = APIRouter(prefix="/api/v1", tags=["messages"])

_limiter = get_rate_limiter()
_send_limit = rate_limit_dependency(
    _limiter,
    "send",
    per_sec_env="AMAIL_RATE_LIMIT_SEND_PER_SEC",
    per_sec_default=10,
    per_min_env="AMAIL_RATE_LIMIT_SEND_PER_MIN",
    per_min_default=60,
)
_receive_limit = rate_limit_dependency(
    _limiter,
    "receive",
    per_sec_env="AMAIL_RATE_LIMIT_RECEIVE_PER_SEC",
    per_sec_default=10,
    per_min_env="AMAIL_RATE_LIMIT_RECEIVE_PER_MIN",
    per_min_default=60,
)


@router.post(
    "/send",
    response_model=EmailResponse,
    summary="Send a single email",
    description=("Send a plain-text email. Accepts a single recipient " "or a list."),
    responses={
        200: {"description": "Email sent"},
        400: {"model": ErrorDetail, "description": "Validation error"},
        500: {"model": ErrorDetail, "description": "Internal error"},
    },
    dependencies=[Depends(require_api_key), Depends(_send_limit)],
)
def send_email(request: EmailRequest) -> EmailResponse:
    """Send a single plain-text email."""
    service = EmailService()

    to_list = [request.to] if isinstance(request.to, str) else request.to
    log.info("send_request", to=to_list)

    result = service.send(request)
    if not result.success:
        raise HTTPException(status_code=500, detail=result.message)
    return result


@router.post(
    "/send/batch",
    response_model=BatchReport,
    summary="Send multiple emails (batch)",
    description=(
        "Send multiple emails with best-effort semantics. If any fail and "
        "ADMIN_EMAIL is configured, a failure report is forwarded."
    ),
    responses={
        200: {"description": "Batch complete with per-email results"},
    },
    dependencies=[Depends(require_api_key)],
)
def send_batch(request: BatchEmailRequest) -> BatchReport:
    """Send multiple emails and return a per-email batch report."""
    service = EmailService()
    log.info("batch_send_request", count=len(request.emails), parallel=request.parallel)
    return service.send_batch(request)


async def _dispatch_inbound(
    request: Request, provider_name: str | None = None
) -> dict[str, Any]:
    """
    Hand an inbound webhook to a provider's receiver.

    The provider owns its transport: it receives the untouched raw body and the
    request headers so it can verify the signature and decode the payload.

    Args:
        request: The incoming request.
        provider_name: Provider to use, or ``None`` for the active provider.

    Returns:
        The receiver's outcome dictionary.

    Raises:
        HTTPException: ``404`` for an unknown provider, ``400`` when the
            receiver raises :class:`WebhookVerificationError`, and ``500`` when
            the provider has no receiver or the receiver reports an error.

    """
    try:
        provider = get_provider(provider_name)
    except ValueError as error:
        detail = (
            f"Unknown provider: {provider_name}"
            if provider_name is not None
            else "Unknown provider"
        )
        raise HTTPException(status_code=404, detail=detail) from error

    receiver = provider.receiver
    if receiver is None:
        detail = (
            "No receiver configured for active provider"
            if provider_name is None
            else f"No receiver configured for provider: {provider_name}"
        )
        raise HTTPException(status_code=500, detail=detail)

    raw_body = await request.body()
    try:
        result = await asyncio.to_thread(
            receiver.handle, raw_body, dict(request.headers)
        )
    except WebhookVerificationError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    if result.get("status") == "error":
        raise HTTPException(
            status_code=500, detail=result.get("reason", "receive failed")
        )

    return result


@router.post(
    "/receive/{provider}",
    summary="Receive an inbound webhook for a provider",
    description=(
        "Dispatches the raw request to the named provider's receiver. The "
        "provider verifies its transport signature and decodes the payload; "
        "verification failures return 400 and processing errors return 500."
    ),
    responses={
        200: {"description": "Webhook processed"},
        400: {"model": ErrorDetail, "description": "Invalid signature or payload"},
        404: {"model": ErrorDetail, "description": "Unknown provider"},
        500: {"model": ErrorDetail, "description": "Receiver missing or failed"},
    },
    dependencies=[Depends(_receive_limit)],
)
async def receive_provider_email(provider: str, request: Request) -> dict[str, Any]:
    """Process an inbound webhook through the named provider's receiver."""
    return await _dispatch_inbound(request, provider)


@router.post(
    "/receive",
    summary="Receive email webhook from the active provider",
    description=(
        "Alias for the active provider's webhook route, so an existing "
        "provider URL keeps working. The receiver verifies the transport "
        "signature and decodes the payload."
    ),
    responses={
        200: {"description": "Webhook processed"},
        400: {"model": ErrorDetail, "description": "Invalid signature or payload"},
        404: {"model": ErrorDetail, "description": "Unknown active provider"},
        500: {"model": ErrorDetail, "description": "Receiver missing or failed"},
    },
    dependencies=[Depends(_receive_limit)],
)
async def receive_email(request: Request) -> dict[str, Any]:
    """Process an inbound webhook through the active provider's receiver."""
    return await _dispatch_inbound(request)
