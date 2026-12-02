from .models import SystemSetting
from .navigation import PORTAL_NAMES, nav_for


def app_context(request):
    ctx = {"system": SystemSetting.load()}
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        ctx["nav_groups"] = nav_for(user, request.path)
        ctx["portal_name"] = PORTAL_NAMES.get(user.role, "")
        ctx["unread_count"] = user.notifications.filter(is_read=False).count()
        ctx["recent_notifications"] = user.notifications.all()[:6]
    return ctx
