"""Email one-time password (OTP) as a second login step for Student, Staff and HOD accounts.

Flow: correct username + password -> a 6-digit code is emailed -> the user enters it on
/accounts/verify-otp/ -> only then is the session logged in.

The code itself is never stored; only an HMAC of it is kept in the cache, together with
the number of wrong tries. It expires after LOGIN_OTP_TTL_SECONDS.
"""
import hashlib
import hmac
import logging
import secrets
import time

from django.conf import settings
from django.core.cache import cache
from django.core.mail import send_mail

log = logging.getLogger(__name__)

SESSION_KEY = "otp_pending"


def ttl():
    return getattr(settings, "LOGIN_OTP_TTL_SECONDS", 300)


def max_attempts():
    return getattr(settings, "LOGIN_OTP_MAX_ATTEMPTS", 3)


def resend_cooldown():
    return getattr(settings, "LOGIN_OTP_RESEND_SECONDS", 60)


def required_for(user):
    """OTP is required for students, staff and HODs (not the Super Admin) when enabled."""
    return getattr(settings, "LOGIN_OTP_ENABLED", False) and user.role in getattr(
        settings, "LOGIN_OTP_ROLES", ("STUDENT", "STAFF", "ADMIN"))


def _cache_key(user_id):
    return f"login-otp:{user_id}"


def _digest(user_id, code):
    msg = f"{user_id}:{code}".encode()
    return hmac.new(settings.SECRET_KEY.encode(), msg, hashlib.sha256).hexdigest()


def mask_email(email):
    name, _, domain = (email or "").partition("@")
    if not domain:
        return email
    shown = name[:2] if len(name) > 2 else name[:1]
    return f"{shown}{'*' * max(len(name) - len(shown), 3)}@{domain}"


def _send(user, code):
    minutes = max(ttl() // 60, 1)
    subject = "[SmartComplaint] Your login verification code"
    body = (f"Hello {user.display_name},\n\n"
            f"Your SmartComplaint login verification code is: {code}\n\n"
            f"It is valid for {minutes} minutes and can be used once. "
            f"If you did not try to sign in, change your password immediately.\n")
    send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [user.email], fail_silently=False)


def issue(request, user, portal, next_url=""):
    """Creates a new code, emails it and remembers the half-finished login in the session.
    Returns True when the email was sent."""
    code = f"{secrets.randbelow(1_000_000):06d}"
    try:
        _send(user, code)
    except Exception:
        log.exception("Could not send login OTP to %s", user.email)
        return False
    cache.set(_cache_key(user.pk), {"hash": _digest(user.pk, code), "attempts": 0,
                                    "expires": time.time() + ttl()}, ttl())
    request.session[SESSION_KEY] = {
        "uid": user.pk, "portal": portal, "next": next_url or "", "sent_at": time.time(),
        "backend": getattr(user, "backend", None) or "django.contrib.auth.backends.ModelBackend",
    }
    if settings.DEBUG and not getattr(settings, "EMAIL_ENABLED", False):
        log.warning("DEV ONLY - login OTP for %s is %s", user.username, code)
    return True


def pending(request):
    return request.session.get(SESSION_KEY)


def clear(request):
    data = request.session.pop(SESSION_KEY, None)
    if data:
        cache.delete(_cache_key(data["uid"]))


def seconds_until_resend(request):
    data = pending(request)
    if not data:
        return 0
    return max(0, int(resend_cooldown() - (time.time() - data.get("sent_at", 0))))


def check(user_id, code):
    """Returns 'ok', 'wrong' (tries left), 'locked' (too many tries) or 'expired'."""
    key = _cache_key(user_id)
    entry = cache.get(key)
    if not entry or entry.get("expires", 0) <= time.time():
        cache.delete(key)
        return "expired"
    code = (code or "").strip().replace(" ", "")
    if code.isdigit() and len(code) == 6 and hmac.compare_digest(entry["hash"], _digest(user_id, code)):
        cache.delete(key)
        return "ok"
    entry["attempts"] += 1
    if entry["attempts"] >= max_attempts():
        cache.delete(key)
        return "locked"
    cache.set(key, entry, max(1, int(entry["expires"] - time.time())))  # keep the original expiry
    return "wrong"


def attempts_left(user_id):
    entry = cache.get(_cache_key(user_id))
    return max_attempts() - entry["attempts"] if entry else 0
