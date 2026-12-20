"""Send email through Brevo's HTTPS API (https://developers.brevo.com/reference/send-transac-email).

Why: Render's free web services block the SMTP ports (25, 465 and 587), so normal SMTP email can't leave the
server; an HTTPS API can. Set in the environment:
    EMAIL_BACKEND=apps.core.mail.BrevoAPIBackend
    BREVO_API_KEY=...            (Brevo: SMTP & API > API keys)
    DEFAULT_FROM_EMAIL=CareerBridge <an-address-you-verified-in-brevo@example.com>
Standard library only, like the Gemini client.
"""
import json
import logging
import urllib.error
import urllib.request
from email.utils import parseaddr

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

logger = logging.getLogger("careerbridge.email")
API_URL = "https://api.brevo.com/v3/smtp/email"


class BrevoAPIBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages:
            try:
                self._send(message)
                sent += 1
            except Exception:  # noqa: BLE001
                logger.exception("Brevo could not send an email.")  # the message body is never logged
                if not self.fail_silently:
                    raise
        return sent

    def _send(self, message):
        if not settings.BREVO_API_KEY:
            raise RuntimeError("BREVO_API_KEY is not set.")
        sender_name, sender_email = parseaddr(message.from_email or settings.DEFAULT_FROM_EMAIL)
        payload = {
            "sender": {"email": sender_email, **({"name": sender_name} if sender_name else {})},
            "to": [{"email": parseaddr(address)[1]} for address in message.to],
            "subject": message.subject,
        }
        html = next((content for content, mimetype in getattr(message, "alternatives", []) if mimetype == "text/html"), None)
        # Brevo takes one body type per request: the HTML version when there is one, otherwise plain text.
        if html:
            payload["htmlContent"] = html
        else:
            payload["textContent"] = message.body
        if message.reply_to:
            payload["replyTo"] = {"email": parseaddr(message.reply_to[0])[1]}
        request = urllib.request.Request(
            API_URL, data=json.dumps(payload).encode(), method="POST",
            headers={"api-key": settings.BREVO_API_KEY, "content-type": "application/json", "accept": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=settings.EMAIL_TIMEOUT) as response:  # noqa: S310
                if response.status >= 300:
                    raise RuntimeError(f"Brevo answered HTTP {response.status}.")
        except urllib.error.HTTPError as error:
            raise RuntimeError(f"Brevo answered HTTP {error.code}.") from None
