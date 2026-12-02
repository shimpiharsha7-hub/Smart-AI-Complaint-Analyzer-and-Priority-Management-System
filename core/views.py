from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts.views import home_url_for

from .models import Department, Notification


def landing(request):
    from complaints.models import CATEGORY_CHOICES
    return render(request, "core/landing.html", {
        "categories": [c for c, _ in CATEGORY_CHOICES],
        "department_count": Department.objects.filter(is_active=True).count(),
    })


@login_required
def home_redirect(request):
    return redirect(home_url_for(request.user))


@login_required
def notifications(request):
    qs = request.user.notifications.all()
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(request, "core/notifications.html", {"page": page})


@login_required
@require_POST
def notification_open(request, pk):
    n = get_object_or_404(Notification, pk=pk, recipient=request.user)
    n.is_read = True
    n.save(update_fields=["is_read"])
    if n.link and url_has_allowed_host_and_scheme(n.link, {request.get_host()}):
        return redirect(n.link)
    return redirect("core:notifications")


@login_required
@require_POST
def notifications_read_all(request):
    request.user.notifications.filter(is_read=False).update(is_read=True)
    return redirect(request.POST.get("next") or "core:notifications")


def error_403(request, exception=None):
    return render(request, "errors/error.html", {"code": 403, "title": "Access denied",
                                                 "text": "You do not have permission to view this page."}, status=403)


def error_404(request, exception=None):
    return render(request, "errors/error.html", {"code": 404, "title": "Page not found",
                                                 "text": "The page or record you requested does not exist, "
                                                         "or you are not authorised to see it."}, status=404)


def error_500(request):
    return render(request, "errors/error.html", {"code": 500, "title": "Something went wrong",
                                                 "text": "An unexpected error occurred. It has been logged."},
                  status=500)
