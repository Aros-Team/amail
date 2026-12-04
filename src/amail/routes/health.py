"""Health check endpoints for the Amail API."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from amail.dependencies import rate_limit_dependency
from amail.logging_config import get_logger
from amail.middleware.rate_limit import get_rate_limiter
from amail.models.schemas import (
    EmailHealthResponse,
    HealthResponse,
    WebhookHealthResponse,
)
from amail.providers import get_provider

router = APIRouter(tags=["health"])
log = get_logger(__name__)

_limiter = get_rate_limiter()
_health_limit = rate_limit_dependency(
    _limiter,
    "health",
    per_sec_env="AMAIL_RATE_LIMIT_HEALTH_PER_SEC",
    per_sec_default=300,
    per_min_env="AMAIL_RATE_LIMIT_HEALTH_PER_MIN",
    per_min_default=300,
)


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Health check",
    description="Simple liveness probe.",
    dependencies=[Depends(_health_limit)],
)
def health_check() -> HealthResponse:
    """Return a simple liveness probe response."""
    return HealthResponse(
        status="healthy",
        timestamp=datetime.now(UTC).isoformat(),
    )


@router.get(
    "/health/provider",
    response_model=EmailHealthResponse,
    summary="Provider connection health",
    description="Verifies API key and connection to the email provider.",
)
def provider_health_check() -> EmailHealthResponse | JSONResponse:
    """Ask the active provider for its connectivity and report it."""
    provider = get_provider()
    health = provider.check_health()
    response = EmailHealthResponse(
        timestamp=datetime.now(UTC).isoformat(),
        **health,
    )

    if response.status != "healthy":
        return JSONResponse(status_code=503, content=response.model_dump())

    return response


@router.get(
    "/health/webhook",
    response_model=WebhookHealthResponse,
    summary="Webhook configuration health",
    description="Checks whether the webhook secret is configured.",
)
def webhook_health_check() -> WebhookHealthResponse:
    """Ask the active provider for its webhook readiness and report it."""
    status = get_provider().webhook_status()
    webhook_configured = status["webhook_secret_configured"]
    routes_loaded = status["routes_loaded"]

    if webhook_configured and routes_loaded:
        webhook_state = "configured"
    elif not webhook_configured:
        webhook_state = "missing_secret"
    else:
        webhook_state = "missing_routes"

    log.info(
        "webhook_health_check",
        webhook_configured=webhook_configured,
        routes_loaded=routes_loaded,
    )

    return WebhookHealthResponse(
        status=webhook_state,
        webhook_secret_configured=webhook_configured,
        routes_loaded=routes_loaded,
        timestamp=datetime.now(UTC).isoformat(),
    )
