from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import redirect, render

from accounts.decorators import student_required

from . import access, services
from .forms import ComplaintForm, FilterForm
from .models import Status
from .views_common import query_string_without_page, status_counts, timeline_for

STEPS = [Status.PENDING, Status.ASSIGNED, Status.IN_PROGRESS, Status.RESOLVED]


@student_required
def dashboard(request):
    qs = access.student_complaints(request.user)
    return render(request, "student/dashboard.html", {
        "stats": status_counts(qs),
        "recent": qs[:6],
    })


@student_required
def submit(request):
    form = ComplaintForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        c = services.submit_complaint(request, request.user, d["title"], d["description"], d["department"],
                                      d.get("attachment"))
        messages.success(request, f"Complaint {c.code} submitted. Our AI classified it as {c.category} "
                                  f"with {c.get_priority_display()} priority.")
        return redirect("student:detail", code=c.code)
    return render(request, "student/submit.html", {"form": form})


@student_required
def complaint_list(request):
    form = FilterForm(request.GET or None)
    qs = form.apply(access.student_complaints(request.user))
    page = Paginator(qs, 12).get_page(request.GET.get("page"))
    return render(request, "student/list.html", {"form": form, "page": page, "qs": query_string_without_page(request)})


@student_required
def detail(request, code):
    c = access.get_for_user(request.user, code)
    if c.status == Status.REJECTED:
        steps = [(Status.PENDING.label, True), ("Rejected", True)]
    else:
        idx = STEPS.index(c.status) if c.status in STEPS else 0
        steps = [(s.label, i <= idx) for i, s in enumerate(STEPS)]
    return render(request, "student/detail.html", {
        "c": c, "timeline": timeline_for(c, student_view=True), "steps": steps,
        "attachments": c.attachments.all(),
    })
