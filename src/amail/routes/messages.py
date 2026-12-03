"""Email messaging API routes for the Amail service."""

import asyncio
import json
from typing import Any

import resend
from fastapi import APIRouter, Depends, HTTPException, Request

from amail.config import get_settings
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
from amail.providers import get_receiver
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


@router.post(
    "/receive",
    summary="Receive email webhook from Resend",
    description=(
        "Resend webhook receiver. Verifies Svix signature, processes "
        "email.received events, forwards to configured target."
    ),
    responses={
        200: {"description": "Webhook processed"},
        400: {"description": "Missing headers or invalid payload"},
    },
    dependencies=[Depends(_receive_limit)],
)
async def receive_email(request: Request) -> dict[str, Any]:
    """Process an incoming Resend webhook with signature verification."""
    settings = get_settings()

    svix_id = request.headers.get("svix-id")
    svix_timestamp = request.headers.get("svix-timestamp")
    svix_signature = request.headers.get("svix-signature")

    if svix_id is None or svix_timestamp is None or svix_signature is None:
        raise HTTPException(status_code=400, detail="Missing Svix webhook headers")

    raw_body = await request.body()

    try:
        verify_options: resend.VerifyWebhookOptions = {
            "payload": raw_body.decode("utf-8"),
            "headers": {
                "id": svix_id,
                "timestamp": svix_timestamp,
                "signature": svix_signature,
            },
            "webhook_secret": settings.resend_webhook_secret,
        }
        resend.Webhooks.verify(verify_options)
    except Exception as e:
        raise HTTPException(
            status_code=400, detail="Webhook signature verification failed"
        ) from e

    try:
        payload_dict = json.loads(raw_body)
    except Exception as e:
        raise HTTPException(status_code=400, detail="Invalid webhook payload") from e

    receiver = get_receiver()
    if receiver is None:
        raise HTTPException(
            status_code=500, detail="No receiver configured for active provider"
        )

    result = await asyncio.to_thread(receiver.receive, payload_dict)

    if result.get("status") == "error":
        raise HTTPException(
            status_code=500, detail=result.get("reason", "receive failed")
        )

    return result
