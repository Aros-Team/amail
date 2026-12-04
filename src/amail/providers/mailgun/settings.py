"""Environment-driven settings owned by the Mailgun provider."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

US_BASE_URL = "https://api.mailgun.net"
EU_BASE_URL = "https://api.eu.mailgun.net"


class MailgunSettings(BaseSettings):
    """
    Mailgun credentials read from the ``MAILGUN_*`` environment variables.

    The ``MAILGUN_`` prefix maps ``MAILGUN_API_KEY`` to :attr:`api_key`,
    ``MAILGUN_DOMAIN`` to :attr:`domain`, ``MAILGUN_WEBHOOK_SIGNING_KEY`` to
    :attr:`webhook_signing_key` and ``MAILGUN_REGION`` to :attr:`region`. An
    unknown region falls back to the US host so a typo never breaks sending.
    """

    api_key: str = ""
    domain: str = ""
    webhook_signing_key: str = ""
    region: str = "us"

    model_config = SettingsConfigDict(
        env_prefix="MAILGUN_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def base_url(self) -> str:
        """Return the Mailgun API host for the configured region."""
        return EU_BASE_URL if self.region.lower() == "eu" else US_BASE_URL


@lru_cache
def get_mailgun_settings() -> MailgunSettings:
    """Return the cached Mailgun settings instance."""
    return MailgunSettings()
