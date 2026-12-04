import re
import tomllib
from pathlib import Path

import pytest

from amail.config import Settings
from amail.providers.resend.settings import ResendSettings, get_resend_settings


def test_settings_defaults() -> None:
    """Verify Settings applies the documented default values."""
    s = Settings(_env_file=None)
    assert s.email_provider == "resend"
    assert s.environment == "development"
    assert s.log_level == "INFO"
    assert not hasattr(s, "resend_api_key")
    assert not hasattr(s, "resend_webhook_secret")
    assert not hasattr(s, "domain")
    assert not hasattr(s, "webhook_emails")
    assert not hasattr(s, "forward_to_email")


def test_resend_settings_defaults_are_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    """ResendSettings has no credentials until the environment provides them."""
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.delenv("RESEND_WEBHOOK_SECRET", raising=False)

    settings = ResendSettings(_env_file=None)

    assert settings.api_key == ""
    assert settings.webhook_secret == ""


def test_resend_settings_map_resend_env_vars(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RESEND_API_KEY and RESEND_WEBHOOK_SECRET map to the provider fields."""
    monkeypatch.setenv("RESEND_API_KEY", "re_env_key")
    monkeypatch.setenv("RESEND_WEBHOOK_SECRET", "whsec_env_secret")
    get_resend_settings.cache_clear()
    try:
        settings = get_resend_settings()
    finally:
        get_resend_settings.cache_clear()

    assert settings.api_key == "re_env_key"
    assert settings.webhook_secret == "whsec_env_secret"


def test_get_resend_settings_is_cached_and_resettable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The factory returns one cached object until the cache is cleared."""
    monkeypatch.setenv("RESEND_API_KEY", "re_cache_key")
    get_resend_settings.cache_clear()
    try:
        first = get_resend_settings()
        second = get_resend_settings()
        assert first is second

        get_resend_settings.cache_clear()
        third = get_resend_settings()
    finally:
        get_resend_settings.cache_clear()

    assert third is not first


def test_settings_version_matches_project() -> None:
    """
    Settings.version must stay in sync with pyproject.toml.

    Release-please bumps both files together (settings.py carries the
    x-release-please-version marker), so this asserts the single source of
    truth instead of pinning a hardcoded literal that goes stale on every
    release.
    """
    project_version = tomllib.loads(Path("pyproject.toml").read_text())["project"][
        "version"
    ]
    s = Settings(_env_file=None)
    assert s.version == project_version
    assert re.fullmatch(
        r"\d+\.\d+\.\d+", s.version
    ), f"expected semver, got {s.version!r}"
