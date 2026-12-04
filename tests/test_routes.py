from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from amail.main import app

client = TestClient(app)


def test_send_plain_text_body_reaches_sender() -> None:
    """Verify POST /send forwards the plain-text body to the sender as text."""
    sender = MagicMock()
    sender.send_with_retry.return_value = {"id": "mock_id", "request_id": "req_1"}
    provider = MagicMock()
    provider.sender = sender

    with (
        patch("amail.services.email_service.get_provider", return_value=provider),
        patch.dict("os.environ", {"AMAIL_API_KEY": "test-key"}),
    ):
        resp = client.post(
            "/api/v1/send",
            json={"to": "user@example.com", "subject": "Hello", "body": "Plain body"},
            headers={"X-API-Key": "test-key"},
        )

    assert resp.status_code == 200
    sender.send_with_retry.assert_called_once_with(
        to=["user@example.com"],
        subject="Hello",
        text="Plain body",
        options={},
    )


def test_send_failure_returns_500() -> None:
    """Verify POST /send translates a sender failure into a 500."""
    sender = MagicMock()
    sender.send_with_retry.side_effect = Exception("provider down")
    provider = MagicMock()
    provider.sender = sender

    with (
        patch("amail.services.email_service.get_provider", return_value=provider),
        patch.dict("os.environ", {"AMAIL_API_KEY": "test-key"}),
    ):
        resp = client.post(
            "/api/v1/send",
            json={"to": "user@example.com", "subject": "Hello", "body": "Plain body"},
            headers={"X-API-Key": "test-key"},
        )

    assert resp.status_code == 500
    assert resp.json()["detail"] == "provider down"


# --- GET /health/provider delegates to the active provider ---


def test_provider_health_healthy_comes_from_provider() -> None:
    """A healthy provider result becomes a 200 model response."""
    provider = MagicMock()
    provider.check_health.return_value = {
        "status": "healthy",
        "latency_ms": 1.25,
        "status_code": 200,
    }

    with patch("amail.routes.health.get_provider", return_value=provider):
        resp = client.get("/health/provider")

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "healthy"
    assert body["latency_ms"] == 1.25
    assert body["status_code"] == 200
    assert body["timestamp"]
    assert "detail" not in body
    provider.check_health.assert_called_once_with()


def test_provider_health_unhealthy_returns_503_model_body() -> None:
    """An unhealthy provider result is returned as the model body, not detail."""
    provider = MagicMock()
    provider.check_health.return_value = {
        "status": "unhealthy",
        "latency_ms": 2.5,
        "status_code": 401,
        "message": "Authentication failed — check API key",
        "error_category": "auth_error",
    }

    with patch("amail.routes.health.get_provider", return_value=provider):
        resp = client.get("/health/provider")

    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "unhealthy"
    assert body["latency_ms"] == 2.5
    assert body["status_code"] == 401
    assert body["message"] == "Authentication failed — check API key"
    assert body["error_category"] == "auth_error"
    assert body["timestamp"]
    assert "detail" not in body


def test_provider_health_missing_key_returns_503_model_body() -> None:
    """The provider's no-key result is exposed directly without a detail wrapper."""
    provider = MagicMock()
    provider.check_health.return_value = {
        "status": "unhealthy",
        "status_code": 503,
        "message": "No API key configured",
    }

    with patch("amail.routes.health.get_provider", return_value=provider):
        resp = client.get("/health/provider")

    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "unhealthy"
    assert body["status_code"] == 503
    assert body["message"] == "No API key configured"
    assert body["timestamp"]
    assert "detail" not in body


# --- GET /health/webhook delegates to the active provider ---


def test_health_webhook_configured_with_secret_and_routes() -> None:
    """The provider reports configured when the secret and routes are present."""
    provider = MagicMock()
    provider.webhook_status.return_value = {
        "webhook_secret_configured": True,
        "routes_loaded": True,
    }

    with patch("amail.routes.health.get_provider", return_value=provider):
        resp = client.get("/health/webhook")

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "configured"
    assert body["webhook_secret_configured"] is True
    assert body["routes_loaded"] is True
    assert body["timestamp"]
    provider.webhook_status.assert_called_once_with()


def test_health_webhook_missing_routes() -> None:
    """The provider reports missing_routes when the routing contract is absent."""
    provider = MagicMock()
    provider.webhook_status.return_value = {
        "webhook_secret_configured": True,
        "routes_loaded": False,
    }

    with patch("amail.routes.health.get_provider", return_value=provider):
        resp = client.get("/health/webhook")

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "missing_routes"
    assert body["webhook_secret_configured"] is True
    assert body["routes_loaded"] is False


def test_health_webhook_missing_secret() -> None:
    """The provider reports missing_secret when the webhook secret is absent."""
    provider = MagicMock()
    provider.webhook_status.return_value = {
        "webhook_secret_configured": False,
        "routes_loaded": True,
    }

    with patch("amail.routes.health.get_provider", return_value=provider):
        resp = client.get("/health/webhook")

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "missing_secret"
    assert body["webhook_secret_configured"] is False
    assert body["routes_loaded"] is True
