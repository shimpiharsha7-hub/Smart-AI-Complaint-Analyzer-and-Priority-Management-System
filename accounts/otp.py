"""Email one-time passwords (OTP).

Used in two places:
* Login  - Student, Staff and HOD: correct password -> code emailed -> /accounts/verify-otp/ -> logged in.
* Sign-up - Student: valid registration form -> code emailed to the college email ->
  /accounts/register/verify/ -> only then is the account created (proves the email is real).

The code itself is never stored; only an HMAC of it is kept in the cache together with the
number of wrong tries and its expiry time.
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

SESSION_KEY = "otp_pending"          # half-finished login
REG_SESSION_KEY = "otp_registration"  # registration waiting for email verification


# ------------------------------------------------------------------ settings
def enabled():
    return getattr(settings, "LOGIN_OTP_ENABLED", False)


def ttl():
    return getattr(settings, "LOGIN_OTP_TTL_SECONDS", 300)


def max_attempts():
    return getattr(settings, "LOGIN_OTP_MAX_ATTEMPTS", 3)


def resend_cooldown():
    return getattr(settings, "LOGIN_OTP_RESEND_SECONDS", 60)


def required_for(user):
    """Login OTP is required for students, staff and HODs (not the Super Admin) when enabled."""
    return enabled() and user.role in getattr(settings, "LOGIN_OTP_ROLES", ("STUDENT", "STAFF", "ADMIN"))


def registration_required():
    return enabled() and getattr(settings, "REGISTRATION_OTP_ENABLED", True)


def mask_email(email):
    name, _, domain = (email or "").partition("@")
    if not domain:
        return email
    shown = name[:2] if len(name) > 2 else name[:1]
    return f"{shown}{'*' * max(len(name) - len(shown), 3)}@{domain}"


# ------------------------------------------------------------------ core (works for any identifier)
def _cache_key(ident):
    return f"otp:{ident}"


def _digest(ident, code):
    return hmac.new(settings.SECRET_KEY.encode(), f"{ident}:{code}".encode(), hashlib.sha256).hexdigest()


def _create_and_send(ident, email, name, purpose):
    code = f"{secrets.randbelow(1_000_000):06d}"
    minutes = max(ttl() // 60, 1)
    if purpose == "register":
        subject = "[SmartComplaint] Verify your email to finish registration"
        intro = "Use this code to verify your email and create your SmartComplaint student account:"
        outro = "If you did not try to register, you can ignore this email."
    else:
        subject = "[SmartComplaint] Your login verification code"
        intro = "Your SmartComplaint login verification code is:"
        outro = "If you did not try to sign in, change your password immediately."
    body = (f"Hello {name},\n\n{intro} {code}\n\n"
            f"It is valid for {minutes} minutes and can be used once. {outro}\n")
    try:
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [email], fail_silently=False)
    except Exception:
        log.exception("Could not send %s OTP to %s", purpose, email)
        return False
    cache.set(_cache_key(ident), {"hash": _digest(ident, code), "attempts": 0, "expires": time.time() + ttl()},
              ttl())
    if settings.DEBUG and not getattr(settings, "EMAIL_ENABLED", False):
        log.warning("DEV ONLY - %s OTP for %s is %s", purpose, email, code)
    return True


def check(ident, code):
    """Returns 'ok', 'wrong' (tries left), 'locked' (too many tries) or 'expired'."""
    key = _cache_key(ident)
    entry = cache.get(key)
    if not entry or entry.get("expires", 0) <= time.time():
        cache.delete(key)
        return "expired"
    code = (code or "").strip().replace(" ", "")
    if code.isdigit() and len(code) == 6 and hmac.compare_digest(entry["hash"], _digest(ident, code)):
        cache.delete(key)
        return "ok"
    entry["attempts"] += 1
    if entry["attempts"] >= max_attempts():
        cache.delete(key)
        return "locked"
    cache.set(key, entry, max(1, int(entry["expires"] - time.time())))  # keep the original expiry
    return "wrong"


def attempts_left(ident):
    entry = cache.get(_cache_key(ident))
    return max_attempts() - entry["attempts"] if entry else 0


def _seconds_until_resend(data):
    if not data:
        return 0
    return max(0, int(resend_cooldown() - (time.time() - data.get("sent_at", 0))))


# ------------------------------------------------------------------ login
def login_ident(user_id):
    return f"login:{user_id}"


def issue(request, user, portal, next_url=""):
    """Emails a login code and remembers the half-finished login. Returns True when sent."""
    if not _create_and_send(login_ident(user.pk), user.email, user.display_name, "login"):
        return False
    request.session[SESSION_KEY] = {
        "uid": user.pk, "portal": portal, "next": next_url or "", "sent_at": time.time(),
        "backend": getattr(user, "backend", None) or "django.contrib.auth.backends.ModelBackend",
    }
    return True


def pending(request):
    return request.session.get(SESSION_KEY)


def clear(request):
    data = request.session.pop(SESSION_KEY, None)
    if data:
        cache.delete(_cache_key(login_ident(data["uid"])))


def seconds_until_resend(request):
    return _seconds_until_resend(pending(request))


# ------------------------------------------------------------------ registration
def reg_ident(email):
    return f"register:{email.lower()}"


def issue_registration(request, data):
    """data: JSON-safe registration details (password already hashed). Returns True when sent."""
    if not _create_and_send(reg_ident(data["email"]), data["email"], data["full_name"], "register"):
        return False
    request.session[REG_SESSION_KEY] = {"data": data, "sent_at": time.time()}
    return True


def registration_pending(request):
    return request.session.get(REG_SESSION_KEY)


def clear_registration(request):
    entry = request.session.pop(REG_SESSION_KEY, None)
    if entry:
        cache.delete(_cache_key(reg_ident(entry["data"]["email"])))


def registration_seconds_until_resend(request):
    return _seconds_until_resend(registration_pending(request))
