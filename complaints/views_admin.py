from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.db.models.functions import TruncMonth
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from accounts.decorators import admin_required
from accounts.models import User
from ai_engine import predictor
from core.models import Department, SystemSetting

from . import access, reports, services
from .forms import AnalyzerForm, AssignForm, FilterForm, ReopenForm, ReviewForm
from .models import CATEGORY_CHOICES, Priority, Status
from .views_common import chart_json, query_string_without_page, status_counts, timeline_for


def _departments(user):
    return Department.objects.filter(id__in=user.admin_department_ids())


def _scope_label(user):
    return "Departments: " + ", ".join(d.name for d in _departments(user))


def _month_series(qs, months=6):
    now = timezone.localtime()
    start = (now.replace(day=1) - timedelta(days=31 * (months - 1))).replace(day=1, hour=0, minute=0, second=0,
                                                                            microsecond=0)
    counts = {r["m"].strftime("%Y-%m"): r["n"] for r in
              qs.filter(created_at__gte=start).annotate(m=TruncMonth("created_at")).values("m").annotate(n=Count("id"))}
    labels, values, cur = [], [], start
    for _ in range(months):
        labels.append(cur.strftime("%b"))
        values.append(counts.get(cur.strftime("%Y-%m"), 0))
        cur = (cur + timedelta(days=32)).replace(day=1)
    return labels, values


@admin_required
def dashboard(request):
    qs = access.admin_complaints(request.user)
    system = SystemSetting.load()
    stats = status_counts(qs)
    open_list = list(qs.filter(status__in=[Status.PENDING, Status.ASSIGNED, Status.IN_PROGRESS]))
    overdue = [c for c in open_list if c.is_overdue(system)]
    urgent = [c for c in open_list if c.priority == "HIGH"][:6]
    cat_counts = dict(qs.values_list("category").annotate(n=Count("id")))
    pri_counts = dict(qs.values_list("priority").annotate(n=Count("id")))
    labels, values = _month_series(qs)
    depts = (_departments(request.user).annotate(
        total=Count("complaints"),
        open=Count("complaints", filter=Q(complaints__status__in=["PENDING", "ASSIGNED", "IN_PROGRESS"])),
        resolved=Count("complaints", filter=Q(complaints__status="RESOLVED")),
        high=Count("complaints", filter=Q(complaints__priority="HIGH")),
    ))
    return render(request, "admin_portal/dashboard.html", {
        "stats": stats, "overdue_count": len(overdue), "urgent": urgent, "recent": qs[:6], "departments": depts,
        "unreviewed": qs.filter(reviewed_at__isnull=True, status__in=["PENDING", "ASSIGNED", "IN_PROGRESS"]).count(),
        "status_chart": chart_json(["Pending", "Assigned", "In Progress", "Resolved", "Rejected"],
                                   [qs.filter(status=s).count() for s in
                                    ["PENDING", "ASSIGNED", "IN_PROGRESS", "RESOLVED", "REJECTED"]]),
        "category_chart": chart_json(*zip(*sorted(cat_counts.items(), key=lambda kv: -kv[1]))) if cat_counts
        else chart_json([], []),
        "priority_chart": chart_json(["High", "Medium", "Low"], [pri_counts.get(p, 0) for p in ("HIGH", "MEDIUM", "LOW")]),
        "trend_chart": chart_json(labels, values),
    })


@admin_required
def complaint_list(request):
    form = FilterForm(request.GET or None, departments=_departments(request.user))
    qs = form.apply(access.admin_complaints(request.user))
    if request.GET.get("view") == "overdue":
        system = SystemSetting.load()
        ids = [c.id for c in qs.filter(status__in=["PENDING", "ASSIGNED", "IN_PROGRESS"]) if c.is_overdue(system)]
        qs = qs.filter(id__in=ids)
    elif request.GET.get("view") == "unreviewed":
        qs = qs.filter(reviewed_at__isnull=True)
    sort = request.GET.get("sort")
    if sort == "priority":
        from django.db.models import Case, IntegerField, Value, When
        qs = qs.annotate(p=Case(When(priority="HIGH", then=Value(0)), When(priority="MEDIUM", then=Value(1)),
                                default=Value(2), output_field=IntegerField())).order_by("p", "-created_at")
    export = request.GET.get("export")
    if export == "xlsx":
        resp = HttpResponse(reports.complaints_xlsx(qs),
                            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resp["Content-Disposition"] = f'attachment; filename="complaints_{timezone.localdate()}.xlsx"'
        return resp
    if export == "pdf":
        resp = HttpResponse(reports.complaints_pdf(qs, _scope_label(request.user)), content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="complaints_{timezone.localdate()}.pdf"'
        return resp
    page = Paginator(qs, 15).get_page(request.GET.get("page"))
    return render(request, "admin_portal/list.html", {
        "form": form, "page": page, "qs": query_string_without_page(request), "view": request.GET.get("view", ""),
    })


@admin_required
def detail(request, code):
    c = access.get_for_user(request.user, code)
    ai = getattr(c, "ai_prediction", None)
    review_form = ReviewForm(initial={"category": c.category, "priority": c.priority}, prefix="review")
    assign_form = AssignForm(complaint=c, prefix="assign")
    reopen_form = ReopenForm(prefix="reopen")
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "review":
                review_form = ReviewForm(request.POST, prefix="review")
                if review_form.is_valid():
                    d = review_form.cleaned_data
                    services.review_prediction(request, c, request.user, d["category"], d["priority"], d["reason"])
                    messages.success(request, "Classification saved. The AI's original prediction is kept for audit.")
                    return redirect("admin:detail", code=c.code)
            elif action == "assign":
                assign_form = AssignForm(request.POST, complaint=c, prefix="assign")
                if assign_form.is_valid():
                    services.assign_complaint(request, c, assign_form.cleaned_data["staff"], request.user,
                                              assign_form.cleaned_data["note"])
                    messages.success(request, f"{c.code} assigned to {assign_form.cleaned_data['staff'].display_name}.")
                    return redirect("admin:detail", code=c.code)
            elif action == "reopen":
                reopen_form = ReopenForm(request.POST, prefix="reopen")
                if reopen_form.is_valid():
                    services.reopen_complaint(request, c, request.user, reopen_form.cleaned_data["reason"])
                    messages.success(request, f"{c.code} reopened.")
                    return redirect("admin:detail", code=c.code)
        except ValidationError as e:
            messages.error(request, " ".join(e.messages))
    return render(request, "admin_portal/detail.html", {
        "c": c, "ai": ai, "review_form": review_form, "assign_form": assign_form, "reopen_form": reopen_form,
        "timeline": timeline_for(c), "attachments": c.attachments.all(),
        "assignments": c.assignments.select_related("staff", "assigned_by"),
        "overdue": c.is_overdue(), "deadline": c.sla_deadline(),
        "student_profile": getattr(c.student, "student_profile", None),
    })


@admin_required
def monitoring(request):
    qs = access.admin_complaints(request.user)
    system = SystemSetting.load()
    open_list = list(qs.filter(status__in=["PENDING", "ASSIGNED", "IN_PROGRESS"]).order_by("created_at"))
    overdue = [c for c in open_list if c.is_overdue(system)]
    unassigned = [c for c in open_list if c.status == "PENDING"]
    stale_cutoff = timezone.now() - timedelta(days=3)
    stale = [c for c in open_list if c.updated_at < stale_cutoff and c not in overdue]
    staff = (User.objects.filter(role="STAFF", staff_profile__department__in=_departments(request.user))
             .select_related("staff_profile__department")
             .annotate(open=Count("assigned_complaints", filter=Q(assigned_complaints__status__in=["ASSIGNED", "IN_PROGRESS"])),
                       in_progress=Count("assigned_complaints", filter=Q(assigned_complaints__status="IN_PROGRESS")),
                       resolved=Count("assigned_complaints", filter=Q(assigned_complaints__status="RESOLVED")),
                       high=Count("assigned_complaints", filter=Q(assigned_complaints__status__in=["ASSIGNED", "IN_PROGRESS"],
                                                                  assigned_complaints__priority="HIGH")))
             .order_by("-open", "full_name"))
    overdue_by_staff = {}
    for c in overdue:
        if c.assigned_to_id:
            overdue_by_staff[c.assigned_to_id] = overdue_by_staff.get(c.assigned_to_id, 0) + 1
    staff = list(staff)
    for s in staff:
        s.overdue = overdue_by_staff.get(s.id, 0)
    return render(request, "admin_portal/monitoring.html", {
        "overdue": overdue, "unassigned": unassigned, "stale": stale, "staff": staff, "system": system,
    })


@admin_required
def report_view(request):
    form = FilterForm(request.GET or None, departments=_departments(request.user))
    for name in ("q", "status"):
        form.fields.pop(name, None)
    qs = form.apply(access.admin_complaints(request.user))
    rep = reports.build_report(qs)
    scope = _scope_label(request.user)
    d = form.cleaned_data if form.is_bound and form.is_valid() else {}
    if d.get("date_from") or d.get("date_to"):
        scope += f" · {d.get('date_from') or '…'} to {d.get('date_to') or '…'}"
    export = request.GET.get("export")
    if export == "pdf":
        resp = HttpResponse(reports.report_pdf(rep, scope), content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="complaint_report_{timezone.localdate()}.pdf"'
        return resp
    if export == "xlsx":
        resp = HttpResponse(reports.report_xlsx(rep, scope),
                            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resp["Content-Disposition"] = f'attachment; filename="complaint_report_{timezone.localdate()}.xlsx"'
        return resp
    return render(request, "admin_portal/reports.html", {
        "form": form, "rep": rep, "scope": scope, "qs": query_string_without_page(request),
        "dept_chart": chart_json([r["name"] for r in rep["by_department"]], [r["total"] for r in rep["by_department"]]),
        "cat_chart": chart_json([r["name"] for r in rep["by_category"]], [r["total"] for r in rep["by_category"]]),
        "pri_chart": chart_json([r["name"] for r in rep["by_priority"]], [r["total"] for r in rep["by_priority"]]),
        "month_chart": chart_json(list(rep["monthly"].keys()), list(rep["monthly"].values())),
        "res_chart": chart_json([r["name"] for r in rep["by_priority"]],
                                [r["avg_hours"] or 0 for r in rep["by_priority"]]),
    })


def ai_context(request, form=None, result=None):
    from datetime import datetime
    metrics = predictor.get_metrics()
    try:
        trained = timezone.localtime(datetime.fromisoformat(metrics["trained_at"]))
    except (KeyError, ValueError):
        trained = None
    return {
        "metrics": metrics, "trained": trained, "form": form or AnalyzerForm(), "result": result,
        "cat_cm": zip(metrics["category"]["test"]["labels"], metrics["category"]["test"]["confusion_matrix"]),
        "pri_cm": zip(metrics["priority"]["test"]["labels"], metrics["priority"]["test"]["confusion_matrix"]),
        "categories": [c for c, _ in CATEGORY_CHOICES], "priorities": [p.value for p in Priority],
    }


@admin_required
def ai_view(request):
    form = AnalyzerForm(request.POST or None)
    result = None
    if request.method == "POST" and form.is_valid():
        result = predictor.analyze(form.cleaned_data["title"], form.cleaned_data["description"])
    return render(request, "shared/ai_model.html", {**ai_context(request, form, result), "can_retrain": False})
