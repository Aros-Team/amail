"""Application environment-driven settings."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-driven application settings."""

    admin_email: str = ""
    api_key: str = ""
    email_provider: str = "resend"
    email_fallback_providers: str = ""
    environment: str = "development"
    version: str = "1.3.2"  # x-release-please-version
    log_level: str = "INFO"
    max_batch_size: int = 25

    @property
    def fallback_providers(self) -> list[str]:
        """
        Return the ordered providers used after the primary fails.

        ``EMAIL_FALLBACK_PROVIDERS`` is a comma-separated list. Entries are
        trimmed, empty values are dropped and duplicates are removed while
        preserving order. The primary ``EMAIL_PROVIDER`` is always excluded, so
        misconfiguring it as a fallback cannot send to itself.

        Returns:
            The provider names to try, in order, after the primary.

        """
        seen: set[str] = set()
        names: list[str] = []
        for raw in self.email_fallback_providers.split(","):
            name = raw.strip()
            if not name or name == self.email_provider or name in seen:
                continue
            seen.add(name)
            names.append(name)
        return names

    # Rate limiting (per-instance, in-memory)
    rate_limit_send_per_sec: int = 10
    rate_limit_send_per_min: int = 60
    rate_limit_receive_per_sec: int = 10
    rate_limit_receive_per_min: int = 60
    rate_limit_health_per_min: int = 300

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )


@lru_cache
def get_settings() -> Settings:
    """Return the cached application settings instance."""
    return Settings()
