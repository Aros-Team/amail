"""Mailgun provider package that self-registers the provider."""

from amail.providers import register
from amail.providers.mailgun.provider import MailgunProvider

register("mailgun", MailgunProvider)

__all__ = ["MailgunProvider"]
