"""Mailgun provider wiring the sender and receiver together."""

from amail.providers.base import EmailProvider
from amail.providers.mailgun.receiver import MailgunReceiver
from amail.providers.mailgun.sender import MailgunSender


class MailgunProvider(EmailProvider):
    """
    Concrete email provider backed by the Mailgun API.

    The provider builds one sender and injects it into the receiver, so inbound
    forwarding uses the same configured sender as outbound sending.
    """

    name = "mailgun"

    def __init__(self) -> None:
        self.sender = MailgunSender()
        self.receiver = MailgunReceiver(sender=self.sender)
