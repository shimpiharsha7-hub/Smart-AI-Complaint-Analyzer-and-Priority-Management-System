from django import template
from django.utils import timezone
from django.utils.html import format_html

register = template.Library()

STATUS_LABELS = {"PENDING": "Pending", "ASSIGNED": "Assigned", "IN_PROGRESS": "In Progress",
                 "RESOLVED": "Resolved", "REJECTED": "Rejected"}
PRIORITY_LABELS = {"HIGH": "High", "MEDIUM": "Medium", "LOW": "Low"}


@register.simple_tag
def icon(name, cls=""):
    return format_html('<svg class="icon {}" aria-hidden="true"><use href="#i-{}"></use></svg>', cls, name)


@register.filter
def status_badge(status):
    return format_html('<span class="badge b-{}">{}</span>', str(status).lower(), STATUS_LABELS.get(status, status))


@register.filter
def priority_badge(priority):
    return format_html('<span class="badge p-{}">{}</span>', str(priority).lower(),
                       PRIORITY_LABELS.get(priority, priority))


@register.filter
def pct(value, digits=0):
    try:
        return f"{float(value) * 100:.{int(digits)}f}%"
    except (TypeError, ValueError):
        return "—"


@register.filter
def pct_int(value):
    try:
        return int(round(float(value) * 100))
    except (TypeError, ValueError):
        return 0


@register.filter
def get_item(d, key):
    try:
        return d.get(key)
    except AttributeError:
        return None


@register.filter
def hours_human(h):
    if h is None or h == "":
        return "—"
    h = float(h)
    if h < 1:
        return f"{round(h * 60)} min"
    if h < 48:
        return f"{h:.1f} h"
    return f"{h / 24:.1f} days"


@register.filter
def since(dt):
    """Compact relative time: '3h ago', '2d ago'."""
    if not dt:
        return ""
    secs = (timezone.now() - dt).total_seconds()
    if secs < 60:
        return "just now"
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if secs >= size:
            return f"{int(secs // size)}{unit} ago"
    return ""


@register.filter
def heat(value, row):
    """Background colour for confusion-matrix cells (share of the true-class row)."""
    try:
        total = sum(row)
        share = float(value) / float(total) if total else 0
    except (TypeError, ValueError):
        share = 0
    alpha = 0.06 + share * 0.84
    color = "255,255,255" if share > 0.55 else "15,23,42"
    return f"background: rgba(13,148,136,{alpha:.2f}); color: rgb({color})"


@register.filter
def row_sum(row):
    return sum(row)


@register.simple_tag(takes_context=True)
def qs_replace(context, **kwargs):
    q = context["request"].GET.copy()
    for k, v in kwargs.items():
        q[k] = v
    return q.urlencode()
