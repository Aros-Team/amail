"""Outbound email sending through the Mailgun API."""

import time
import uuid
from typing import Any

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from amail.config.routing import load_routing_config
from amail.logging_config import get_logger
from amail.providers.mailgun.errors import (
    MailgunAPIError,
    MailgunConnectionError,
    MailgunError,
    MailgunRateLimitError,
    MailgunServerError,
)
from amail.providers.mailgun.settings import MailgunSettings, get_mailgun_settings

log = get_logger(__name__)

AUTH_STATUS_CODES = (401, 403)
QUOTA_ERROR_TOKENS = ("quota", "credit", "limit")


class MailgunSender:
    """Send emails through Mailgun, mapping HTTP failures to typed errors."""

    def __init__(
        self,
        client: httpx.Client | None = None,
        settings: MailgunSettings | None = None,
    ) -> None:
        self._settings = settings or get_mailgun_settings()
        self._client = client or httpx.Client(timeout=10)

    def send(
        self,
        to: list[str],
        subject: str,
        html: str | None = None,
        text: str | None = None,
        options: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """Send an email and return its id and request id."""
        options = options or {}
        routing = load_routing_config()
        from_email = options.get("from_email") or (
            f"noreply@{routing.domain}" if routing and routing.domain else ""
        )
        req_id = request_id or str(uuid.uuid4())

        log.info(
            "email_send_start",
            request_id=req_id,
            to=to,
            subject=subject[:100] if subject else "",
        )

        start_time = time.perf_counter()

        data: dict[str, Any] = {
            "from": from_email,
            "to": to,
            "subject": subject,
        }
        if text is not None:
            data["text"] = text
        if html is not None:
            data["html"] = html
        if options.get("cc"):
            data["cc"] = options["cc"]
        if options.get("bcc"):
            data["bcc"] = options["bcc"]
        if options.get("reply_to"):
            data["h:Reply-To"] = options["reply_to"]

        url = f"{self._settings.base_url}/v3/{self._settings.domain}/messages"

        try:
            response = self._client.post(
                url,
                data=data,
                auth=("api", self._settings.api_key),
            )
        except httpx.HTTPError as e:
            duration_ms = (time.perf_counter() - start_time) * 1000
            log.error(
                "email_send_failure",
                request_id=req_id,
                to=to,
                duration_ms=round(duration_ms, 2),
                error_type="connection_error",
                error_message=str(e),
            )
            raise MailgunConnectionError(str(e)) from e

        if response.status_code >= 400:
            duration_ms = (time.perf_counter() - start_time) * 1000
            self._raise_api_error(
                response,
                request_id=req_id,
                to=to,
                duration_ms=duration_ms,
            )

        duration_ms = (time.perf_counter() - start_time) * 1000
        email_id = response.json().get("id", "")

        log.info(
            "email_send_success",
            request_id=req_id,
            to=to,
            duration_ms=round(duration_ms, 2),
            mailgun_id=email_id,
        )

        return {"id": email_id, "request_id": req_id}

    def _raise_api_error(
        self,
        response: httpx.Response,
        *,
        request_id: str,
        to: list[str],
        duration_ms: float,
    ) -> None:
        """Log a failed response and raise the matching typed error."""
        status_code = response.status_code
        message = response.text or f"Mailgun returned HTTP {status_code}"

        if status_code == 402 or (
            status_code == 403
            and any(token in message.lower() for token in QUOTA_ERROR_TOKENS)
        ):
            error_type = "quota_exceeded"
            error: MailgunAPIError = MailgunAPIError(message, status_code, error_type)
        elif status_code in AUTH_STATUS_CODES:
            error_type = "authentication_error"
            error = MailgunAPIError(message, status_code, error_type)
        elif status_code == 429:
            error_type = "rate_limit"
            error = MailgunRateLimitError(
                message,
                status_code,
                reset_at=self._reset_at(response),
            )
        elif status_code >= 500:
            error_type = "server_error"
            error = MailgunServerError(message, status_code)
        elif status_code == 400:
            error_type = "validation_error"
            error = MailgunAPIError(message, status_code, error_type)
        else:
            error_type = "client_error"
            error = MailgunAPIError(message, status_code, error_type)

        log.error(
            "email_send_failure",
            request_id=request_id,
            to=to,
            duration_ms=round(duration_ms, 2),
            error_type=error_type,
            error_message=message,
            status_code=status_code,
        )
        raise error

    def _reset_at(self, response: httpx.Response) -> int | None:
        """Return the Retry-After seconds from a rate-limit response, if any."""
        retry_after = response.headers.get("retry-after", "")
        return int(retry_after) if retry_after.isdigit() else None

    def send_with_retry(
        self,
        to: list[str],
        subject: str,
        html: str | None = None,
        text: str | None = None,
        options: dict[str, Any] | None = None,
        max_attempts: int = 3,
    ) -> dict[str, Any]:
        """Send an email, retrying transient failures up to max_attempts."""
        request_id = str(uuid.uuid4())

        log.info(
            "email_send_with_retry_start",
            request_id=request_id,
            to=to,
            max_attempts=max_attempts,
        )

        attempt_counter: dict[str, int] = {"count": 0}

        @retry(
            stop=stop_after_attempt(max_attempts),
            wait=wait_exponential(multiplier=1, min=1, max=10),
            retry=retry_if_exception_type(
                (MailgunRateLimitError, MailgunServerError, MailgunConnectionError)
            ),
            before_sleep=lambda retry_state: log.warning(
                "email_send_retry",
                request_id=request_id,
                to=to,
                attempt=retry_state.attempt_number,
                max_attempts=max_attempts,
                wait_seconds=retry_state.next_action.sleep
                if retry_state.next_action
                else None,
            ),
        )
        def _send_with_retry() -> dict[str, Any]:
            attempt_counter["count"] += 1
            log.info(
                "email_send_attempt",
                request_id=request_id,
                to=to,
                attempt=attempt_counter["count"],
            )
            return self.send(
                to,
                subject,
                html=html,
                text=text,
                options=options,
                request_id=request_id,
            )

        try:
            result = _send_with_retry()
            log.info("email_send_with_retry_success", request_id=request_id, to=to)
            return result
        except MailgunRateLimitError as e:
            log.error(
                "email_send_rate_limited",
                request_id=request_id,
                to=to,
                status_code=e.status_code,
                reset_at=e.reset_at,
            )
            raise
        except MailgunConnectionError as e:
            log.error(
                "email_send_connection_failed",
                request_id=request_id,
                to=to,
                error_message=e.message,
            )
            raise
        except MailgunError as e:
            log.error(
                "email_send_with_retry_failure",
                request_id=request_id,
                to=to,
                error_type=e.error_type,
                error_message=e.message,
                status_code=e.status_code,
            )
            raise
