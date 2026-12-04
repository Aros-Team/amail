"""Mailgun provider wiring the sender into the provider registry."""

from amail.providers.base import EmailProvider
from amail.providers.mailgun.sender import MailgunSender


class MailgunProvider(EmailProvider):
    """
    Concrete email provider backed by the Mailgun API.

    Outbound sending is wired through :class:`MailgunSender`. Inbound webhook
    handling is added by a later activity, so :attr:`receiver` stays ``None``
    and the base webhook status applies.
    """

    name = "mailgun"

    def __init__(self) -> None:
        self.sender = MailgunSender()
        self.receiver = None
