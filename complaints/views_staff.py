from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.shortcuts import redirect, render

from accounts.decorators import staff_required
from core.models import SystemSetting

from . import access, services
from .forms import FilterForm, StaffUpdateForm
from .models import ComplaintUpdate
from .views_common import query_string_without_page, status_counts, timeline_for


@staff_required
def dashboard(request):
    qs = access.staff_complaints(request.user)
    system = SystemSetting.load()
    open_qs = [c for c in qs.filter(status__in=["ASSIGNED", "IN_PROGRESS"]).order_by("created_at")]
    overdue = [c for c in open_qs if c.is_overdue(system)]
    priority_order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    queue = sorted(open_qs, key=lambda c: (priority_order[c.priority], c.created_at))[:6]
    return render(request, "staff/dashboard.html", {
        "stats": status_counts(qs), "queue": queue, "overdue_count": len(overdue),
        "recent": qs.order_by("-updated_at")[:5],
    })


@staff_required
def complaint_list(request):
    form = FilterForm(request.GET or None)
    qs = form.apply(access.staff_complaints(request.user))
    page = Paginator(qs, 15).get_page(request.GET.get("page"))
    return render(request, "staff/list.html", {"form": form, "page": page, "qs": query_string_without_page(request)})


@staff_required
def detail(request, code):
    c = access.get_for_user(request.user, code)
    form = StaffUpdateForm(request.POST or None, complaint=c)
    if request.method == "POST" and form.is_valid():
        try:
            services.staff_update(request, c, request.user, form.cleaned_data["status"], form.cleaned_data["message"])
            messages.success(request, "Complaint updated.")
            return redirect("staff:detail", code=c.code)
        except ValidationError as e:
            form.add_error(None, e)
    return render(request, "staff/detail.html", {
        "c": c, "form": form, "timeline": timeline_for(c), "attachments": c.attachments.all(),
        "assignment": c.assignments.filter(is_active=True).select_related("assigned_by").first(),
        "overdue": c.is_overdue(), "deadline": c.sla_deadline(),
    })


@staff_required
def history(request):
    updates = (ComplaintUpdate.objects.filter(author=request.user)
               .select_related("complaint").order_by("-created_at"))
    page = Paginator(updates, 20).get_page(request.GET.get("page"))
    return render(request, "staff/history.html", {"page": page})
