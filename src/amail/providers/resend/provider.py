"""Resend provider wiring sender and receiver together."""

from amail.providers.base import EmailProvider
from amail.providers.resend.receiver import ResendReceiver
from amail.providers.resend.sender import ResendSender


class ResendProvider(EmailProvider):
    """
    Concrete email provider backed by the Resend API.

    The provider builds one sender and injects it into the receiver, so inbound
    forwarding uses the same configured sender as outbound sending.
    """

    name = "resend"

    def __init__(self) -> None:
        self.sender = ResendSender()
        self.receiver = ResendReceiver(sender=self.sender)
