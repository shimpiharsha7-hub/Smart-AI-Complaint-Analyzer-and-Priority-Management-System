"""Email backend that sends through Brevo's HTTPS API instead of SMTP.

Render's free plan blocks outbound SMTP ports (25, 465, 587), so Gmail SMTP cannot work there.
Brevo (free plan) is called over normal HTTPS (port 443), which is allowed.
Needs only the standard library - no extra package.
"""
import json
import logging
import urllib.error
import urllib.request
from email.utils import parseaddr

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

log = logging.getLogger(__name__)
API_URL = "https://api.brevo.com/v3/smtp/email"


class BrevoEmailBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        sent = 0
        for msg in email_messages or []:
            try:
                self._send(msg)
                sent += 1
            except Exception:
                log.exception("Brevo email to %s failed", msg.to)
                if not self.fail_silently:
                    raise
        return sent

    def _send(self, msg):
        name, addr = parseaddr(msg.from_email or settings.DEFAULT_FROM_EMAIL)
        payload = {
            "sender": {"name": name or "SmartComplaint", "email": addr},
            "to": [{"email": parseaddr(t)[1]} for t in msg.to],
            "subject": msg.subject,
            "textContent": msg.body,
        }
        for alt in getattr(msg, "alternatives", []) or []:
            content, mimetype = alt[0], alt[1]
            if mimetype == "text/html":  # Brevo accepts only one body type per request
                payload.pop("textContent", None)
                payload["htmlContent"] = content
        req = urllib.request.Request(API_URL, data=json.dumps(payload).encode(), method="POST", headers={
            "api-key": settings.BREVO_API_KEY, "accept": "application/json", "content-type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=getattr(settings, "EMAIL_TIMEOUT", 10) or 10) as resp:
                if resp.status >= 300:
                    raise RuntimeError(f"Brevo returned HTTP {resp.status}")
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:300]
            raise RuntimeError(f"Brevo rejected the email (HTTP {e.code}): {detail}") from e


class GmailScriptEmailBackend(BaseEmailBackend):
    """Sends through a Google Apps Script web app that runs in your own Gmail account.

    No third-party email service needed: the script (see docs/GMAIL_SCRIPT_EMAIL.md) calls
    MailApp.sendEmail from your Gmail, and Django reaches it over HTTPS (port 443), which
    Render's free plan allows. Free Gmail accounts can email about 100 recipients a day.
    """

    def send_messages(self, email_messages):
        sent = 0
        for msg in email_messages or []:
            try:
                self._send(msg)
                sent += 1
            except Exception:
                log.exception("Gmail script email to %s failed", msg.to)
                if not self.fail_silently:
                    raise
        return sent

    def _send(self, msg):
        name, _ = parseaddr(msg.from_email or settings.DEFAULT_FROM_EMAIL)
        html = ""
        for alt in getattr(msg, "alternatives", []) or []:
            if alt[1] == "text/html":
                html = alt[0]
        payload = {
            "secret": settings.GMAIL_SCRIPT_SECRET,
            "to": ",".join(parseaddr(t)[1] for t in msg.to),
            "subject": msg.subject,
            "body": msg.body,
            "html": html,
            "name": name or "SmartComplaint",
        }
        req = urllib.request.Request(settings.GMAIL_SCRIPT_URL, data=json.dumps(payload).encode(), method="POST",
                                     headers={"content-type": "application/json"})
        # Google answers with a redirect to the script's output; urllib follows it automatically.
        with urllib.request.urlopen(req, timeout=getattr(settings, "EMAIL_TIMEOUT", 10) or 15) as resp:
            text = resp.read().decode(errors="replace")
        try:
            result = json.loads(text)
        except ValueError:
            raise RuntimeError(f"Gmail script returned an unexpected reply: {text[:200]}")
        if not result.get("ok"):
            raise RuntimeError(f"Gmail script refused the email: {result.get('error')}")
