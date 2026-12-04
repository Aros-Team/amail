"""Provider registry and factory helpers."""

from typing import TYPE_CHECKING

from amail.contracts.receiver import EmailReceiver
from amail.contracts.sender import EmailSender

if TYPE_CHECKING:
    from amail.providers.base import EmailProvider

_registry: dict[str, type["EmailProvider"]] = {}
_provider_instance: dict[str, "EmailProvider"] = {}


def register(name: str, cls: type["EmailProvider"]) -> None:
    """Register a provider class under the given name."""
    _registry[name] = cls


def get_provider(name: str | None = None) -> "EmailProvider":
    """Return a cached provider instance, optionally selecting by name."""
    from amail.config import get_settings

    provider_name = name or get_settings().email_provider
    if provider_name not in _registry:
        msg = f"Unknown provider: {provider_name}. Available: {list(_registry.keys())}"
        raise ValueError(msg)

    if provider_name not in _provider_instance:
        _provider_instance[provider_name] = _registry[provider_name]()
    return _provider_instance[provider_name]


def reset_provider(name: str | None = None) -> None:
    """Clear cached provider so next get_provider() creates a new one."""
    from amail.config import get_settings

    provider_name = name or get_settings().email_provider
    _provider_instance.pop(provider_name, None)


def get_sender(provider: "EmailProvider | None" = None) -> EmailSender:
    """
    Return the sender the service should use for outbound mail.

    When ``EMAIL_FALLBACK_PROVIDERS`` is empty this is the active provider's
    sender. Otherwise it is a :class:`~amail.providers.failover.FailoverSender`
    wrapping the active provider first and the configured fallbacks in order.
    An unknown fallback name raises ``ValueError`` from :func:`get_provider`; it
    is a configuration error, not something to hide behind the primary.

    Args:
        provider: The already-resolved active provider. Passing it keeps the
            caller's provider injection point authoritative and avoids resolving
            the active provider twice. Defaults to :func:`get_provider`.

    Returns:
        The active sender, or the failover composite when fallbacks exist.

    """
    from amail.config import get_settings
    from amail.providers.failover import FailoverSender

    active = provider or get_provider()
    fallback_names = get_settings().fallback_providers
    if not fallback_names:
        return active.sender

    providers: list[tuple[str, EmailSender]] = [(active.name, active.sender)]
    providers.extend((name, get_provider(name).sender) for name in fallback_names)
    return FailoverSender(providers)


def get_receiver() -> EmailReceiver | None:
    """Return the active provider's receiver, if any."""
    return get_provider().receiver


__all__ = ["register", "get_provider", "get_sender", "get_receiver", "reset_provider"]
