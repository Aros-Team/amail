"""Environment-driven settings owned by the Resend provider."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class ResendSettings(BaseSettings):
    """
    Resend credentials read from the ``RESEND_*`` environment variables.

    The ``RESEND_`` prefix maps ``RESEND_API_KEY`` to :attr:`api_key` and
    ``RESEND_WEBHOOK_SECRET`` to :attr:`webhook_secret`, so the deployed
    environment variable names stay unchanged.
    """

    api_key: str = ""
    webhook_secret: str = ""

    model_config = SettingsConfigDict(
        env_prefix="RESEND_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_resend_settings() -> ResendSettings:
    """Return the cached Resend settings instance."""
    return ResendSettings()
