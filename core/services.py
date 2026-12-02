import logging

from django.conf import settings
from django.core.mail import send_mail

from .models import AuditLog, Notification

log = logging.getLogger(__name__)


def client_ip(request):
    if request is None:
        return None
    fwd = request.META.get("HTTP_X_FORWARDED_FOR")
    ip = fwd.split(",")[0].strip() if fwd else request.META.get("REMOTE_ADDR")
    return ip or None


def audit(request, action, description, target=None, details=None, actor=None):
    """Records who did what, when and from where."""
    user = actor or (request.user if request is not None and request.user.is_authenticated else None)
    try:
        AuditLog.objects.create(
            actor=user,
            actor_username=user.username if user else "",
            actor_role=user.role if user else "",
            action=action,
            target_type=target.__class__.__name__ if target is not None else "",
            target_id=str(getattr(target, "code", None) or getattr(target, "pk", "") or "") if target is not None else "",
            description=description[:500],
            details=details or {},
            ip_address=client_ip(request),
        )
    except Exception:  # auditing must never break the user's action
        log.exception("Failed to write audit log")


def notify(user, title, message="", link="", level=Notification.Level.INFO, email=False):
    """Creates an in-app notification and, when SMTP is configured, sends an email."""
    if user is None or not user.is_active:
        return None
    n = Notification.objects.create(recipient=user, title=title[:160], message=message, link=link, level=level)
    if email and user.email:
        try:
            body = f"{message}\n\n" + (f"Open: {settings.SITE_URL.rstrip('/')}{link}\n" if getattr(settings, "SITE_URL", "") and link else "")
            send_mail(f"[SmartComplaint] {title}", body, settings.DEFAULT_FROM_EMAIL, [user.email], fail_silently=False)
            n.emailed = settings.EMAIL_ENABLED
            n.save(update_fields=["emailed"])
        except Exception:
            log.exception("Email notification to %s failed", user.email)
    return n
