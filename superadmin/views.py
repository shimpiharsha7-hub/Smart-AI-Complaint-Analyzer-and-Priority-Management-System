import secrets
import string

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts.decorators import superadmin_required
from accounts.models import AdminProfile, StaffProfile, User
from ai_engine import predictor, training
from complaints.models import Complaint, ComplaintAssignment, ComplaintUpdate, Status
from complaints.views_admin import _month_series, ai_context
from complaints.views_common import chart_json, query_string_without_page, status_counts
from core.models import AllowedEmailDomain, AuditLog, Department, SystemSetting
from core.services import audit

from .forms import AdminAccountForm, DepartmentForm, DomainForm, SettingsForm, StaffAccountForm


def temp_password():
    alphabet = string.ascii_letters + string.digits
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(10)) + secrets.choice("@#$%&") + secrets.choice(string.digits)
        if any(c.islower() for c in pw) and any(c.isupper() for c in pw):
            return pw


def _show_credentials(request, user, password, reason):
    request.session["new_credentials"] = {"name": user.display_name, "username": user.username,
                                          "password": password, "reason": reason}


def _pop_credentials(request):
    return request.session.pop("new_credentials", None)


@superadmin_required
def dashboard(request):
    complaints = Complaint.objects.all()
    users = User.objects.values("role").annotate(n=Count("id"))
    role_counts = {r["role"]: r["n"] for r in users}
    dept = (Department.objects.annotate(n=Count("complaints")).order_by("-n")[:8])
    labels, values = _month_series(complaints)
    return render(request, "superadmin/dashboard.html", {
        "role_counts": role_counts,
        "dept_count": Department.objects.count(), "active_dept_count": Department.objects.filter(is_active=True).count(),
        "stats": status_counts(complaints),
        "inactive_users": User.objects.filter(is_active=False).count(),
        "recent_logs": AuditLog.objects.select_related("actor")[:8],
        "dept_chart": chart_json([d.code for d in dept], [d.n for d in dept]),
        "status_chart": chart_json([s.label for s in Status], [complaints.filter(status=s).count() for s in Status]),
        "trend_chart": chart_json(labels, values),
        "role_chart": chart_json(["Students", "Staff", "Admins"],
                                 [role_counts.get("STUDENT", 0), role_counts.get("STAFF", 0), role_counts.get("ADMIN", 0)]),
        "metrics": predictor.get_metrics(),
    })


# ---------------------------------------------------------------- departments
@superadmin_required
def departments(request):
    q = request.GET.get("q", "").strip()
    qs = Department.objects.annotate(
        n_complaints=Count("complaints", distinct=True), n_staff=Count("staff_members", distinct=True),
        n_admins=Count("admins", distinct=True))
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(code__icontains=q))
    return render(request, "superadmin/departments.html", {"departments": qs, "q": q})


@superadmin_required
def department_form(request, pk=None):
    dept = get_object_or_404(Department, pk=pk) if pk else None
    form = DepartmentForm(request.POST or None, instance=dept)
    if request.method == "POST" and form.is_valid():
        d = form.save()
        audit(request, "DEPARTMENT_UPDATED" if pk else "DEPARTMENT_CREATED",
              f"Department {d.code} {'updated' if pk else 'created'}", target=d)
        messages.success(request, f"Department {d.name} saved.")
        return redirect("superadmin:departments")
    return render(request, "superadmin/form.html", {
        "form": form, "title": f"Edit department · {dept.name}" if dept else "Add department",
        "back": "superadmin:departments"})


@superadmin_required
@require_POST
def department_toggle(request, pk):
    d = get_object_or_404(Department, pk=pk)
    d.is_active = not d.is_active
    d.save(update_fields=["is_active", "updated_at"])
    audit(request, "DEPARTMENT_TOGGLED", f"Department {d.code} {'activated' if d.is_active else 'deactivated'}", target=d)
    messages.success(request, f"{d.name} is now {'active' if d.is_active else 'inactive'}.")
    return redirect("superadmin:departments")


@superadmin_required
@require_POST
def department_delete(request, pk):
    d = get_object_or_404(Department, pk=pk)
    n_complaints = d.complaints.count()
    n_staff = d.staff_members.count()
    if n_complaints or n_staff:
        parts = []
        if n_staff:
            parts.append(f"{n_staff} staff member(s)")
        if n_complaints:
            parts.append(f"{n_complaints} complaint(s)")
        messages.error(request, f"{d.name} cannot be deleted because it still has {' and '.join(parts)}. "
                                f"Move or delete them first, or deactivate the department instead.")
        return redirect("superadmin:departments")
    name, code = d.name, d.code
    audit(request, "DEPARTMENT_DELETED", f"Department {code} ({name}) deleted", target=d)
    d.delete()  # students are unlinked (SET_NULL) and HOD links are removed automatically
    messages.success(request, f"Department {name} deleted.")
    return redirect("superadmin:departments")


# ---------------------------------------------------------------- staff & admins
ACCOUNT_KINDS = {
    "staff": {"role": User.Role.STAFF, "form": StaffAccountForm, "label": "Staff", "list": "superadmin:staff"},
    "admin": {"role": User.Role.ADMIN, "form": AdminAccountForm, "label": "HOD", "list": "superadmin:admins"},
}


def _account_list(request, kind):
    cfg = ACCOUNT_KINDS[kind]
    qs = User.objects.filter(role=cfg["role"])
    if kind == "staff":
        qs = qs.select_related("staff_profile__department").annotate(
            open=Count("assigned_complaints", filter=Q(assigned_complaints__status__in=["ASSIGNED", "IN_PROGRESS"])))
    else:
        qs = qs.select_related("admin_profile").prefetch_related("admin_profile__departments")
    q = request.GET.get("q", "").strip()
    dept = request.GET.get("department", "")
    state = request.GET.get("state", "")
    if q:
        qs = qs.filter(Q(full_name__icontains=q) | Q(username__icontains=q) | Q(email__icontains=q))
    if dept.isdigit():
        qs = qs.filter(staff_profile__department_id=dept) if kind == "staff" else qs.filter(
            admin_profile__departments__id=dept)
    if state in ("active", "inactive"):
        qs = qs.filter(is_active=state == "active")
    page = Paginator(qs.distinct(), 15).get_page(request.GET.get("page"))
    return render(request, "superadmin/accounts.html", {
        "kind": kind, "cfg": cfg, "page": page, "q": q, "dept": dept, "state": state,
        "departments": Department.objects.all(), "credentials": _pop_credentials(request),
        "qs": query_string_without_page(request),
    })


def _account_form(request, kind, pk=None):
    cfg = ACCOUNT_KINDS[kind]
    user = get_object_or_404(User, pk=pk, role=cfg["role"]) if pk else None
    initial = {}
    if user:
        initial = {"full_name": user.full_name, "username": user.username, "email": user.email, "phone": user.phone,
                   "is_active": user.is_active}
        prof = getattr(user, "staff_profile" if kind == "staff" else "admin_profile", None)
        if prof:
            initial.update(employee_id=prof.employee_id, designation=prof.designation)
            if kind == "staff":
                initial["department"] = prof.department_id
            else:
                initial["departments"] = list(prof.departments.values_list("id", flat=True))
    form = cfg["form"](request.POST or None, instance=user, initial=initial)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        password = None
        with transaction.atomic():
            if user is None:
                password = temp_password()
                user = User.objects.create_user(username=d["username"], email=d["email"], password=password,
                                                full_name=d["full_name"], phone=d.get("phone", ""), role=cfg["role"],
                                                is_active=d["is_active"], must_change_password=True)
            else:
                user.full_name, user.email, user.phone, user.is_active = (d["full_name"], d["email"],
                                                                          d.get("phone", ""), d["is_active"])
                user.save()
            if kind == "staff":
                old_dept = getattr(getattr(user, "staff_profile", None), "department_id", None)
                StaffProfile.objects.update_or_create(user=user, defaults={
                    "employee_id": d["employee_id"], "department": d["department"],
                    "designation": d.get("designation", "")})
                if old_dept and old_dept != d["department"].id:
                    n = user.assigned_complaints.filter(status__in=["ASSIGNED", "IN_PROGRESS"]).count()
                    if n:
                        messages.warning(request, f"{user.display_name} still has {n} open complaint(s) in the "
                                                  f"previous department; ask that department's admin to reassign them.")
            else:
                prof, _ = AdminProfile.objects.update_or_create(user=user, defaults={
                    "employee_id": d["employee_id"], "designation": d.get("designation", "")})
                prof.departments.set(d["departments"])
        audit(request, f"{kind.upper()}_{'UPDATED' if pk else 'CREATED'}",
              f"{cfg['label']} account {user.username} {'updated' if pk else 'created'}", target=user,
              details={"active": user.is_active})
        if password:
            _show_credentials(request, user, password, "Account created")
        messages.success(request, f"{cfg['label']} account {user.username} saved.")
        return redirect(cfg["list"])
    return render(request, "superadmin/form.html", {
        "form": form, "back": cfg["list"],
        "title": f"Edit {cfg['label'].lower()} · {user.display_name}" if user else f"Add {cfg['label'].lower()} account",
        "note": None if user else "A secure temporary password is generated automatically and shown once. "
                                  "The user must change it at first login."})


def _account_toggle(request, kind, pk):
    cfg = ACCOUNT_KINDS[kind]
    user = get_object_or_404(User, pk=pk, role=cfg["role"])
    user.is_active = not user.is_active
    user.save(update_fields=["is_active"])
    audit(request, f"{kind.upper()}_TOGGLED", f"{user.username} {'activated' if user.is_active else 'deactivated'}",
          target=user)
    messages.success(request, f"{user.display_name} is now {'active' if user.is_active else 'deactivated'}.")
    return redirect(cfg["list"])


def _account_reset(request, kind, pk):
    cfg = ACCOUNT_KINDS[kind]
    user = get_object_or_404(User, pk=pk, role=cfg["role"])
    password = temp_password()
    user.set_password(password)
    user.must_change_password = True
    user.save(update_fields=["password", "must_change_password"])
    audit(request, "CREDENTIALS_RESET", f"Password reset for {user.username}", target=user)
    _show_credentials(request, user, password, "Password reset")
    return redirect(cfg["list"])


def _account_delete(request, kind, pk):
    cfg = ACCOUNT_KINDS[kind]
    user = get_object_or_404(User, pk=pk, role=cfg["role"])
    username, name = user.username, user.display_name
    with transaction.atomic():
        reopened = 0
        if kind == "staff":
            # Complaints still being worked on go back to the HOD's queue so they can be reassigned.
            open_qs = Complaint.objects.filter(assigned_to=user, status__in=[Status.ASSIGNED, Status.IN_PROGRESS])
            for c in open_qs:
                old = c.status
                c.status = Status.PENDING
                c.assigned_to = None
                c.save(update_fields=["status", "assigned_to", "updated_at"])
                ComplaintUpdate.objects.create(
                    complaint=c, author=request.user, kind=ComplaintUpdate.Kind.STATUS, old_status=old,
                    new_status=Status.PENDING, visible_to_student=False,
                    message=f"Assigned staff member {name} was removed from the system. Awaiting reassignment.")
                reopened += 1
            # Assignment history rows reference the staff account and would block deletion.
            ComplaintAssignment.objects.filter(staff=user).delete()
        audit(request, f"{kind.upper()}_DELETED", f"{cfg['label']} account {username} ({name}) deleted",
              target=user, details={"reopened_complaints": reopened})
        user.delete()
    msg = f"{cfg['label']} account {username} deleted."
    if reopened:
        msg += f" {reopened} open complaint(s) were returned to Pending for the HOD to reassign."
    messages.success(request, msg)
    return redirect(cfg["list"])


staff_list = superadmin_required(lambda r: _account_list(r, "staff"))
admin_list = superadmin_required(lambda r: _account_list(r, "admin"))
staff_add = superadmin_required(lambda r: _account_form(r, "staff"))
admin_add = superadmin_required(lambda r: _account_form(r, "admin"))
staff_edit = superadmin_required(lambda r, pk: _account_form(r, "staff", pk))
admin_edit = superadmin_required(lambda r, pk: _account_form(r, "admin", pk))
staff_toggle = superadmin_required(require_POST(lambda r, pk: _account_toggle(r, "staff", pk)))
admin_toggle = superadmin_required(require_POST(lambda r, pk: _account_toggle(r, "admin", pk)))
staff_reset = superadmin_required(require_POST(lambda r, pk: _account_reset(r, "staff", pk)))
admin_reset = superadmin_required(require_POST(lambda r, pk: _account_reset(r, "admin", pk)))
staff_delete = superadmin_required(require_POST(lambda r, pk: _account_delete(r, "staff", pk)))
admin_delete = superadmin_required(require_POST(lambda r, pk: _account_delete(r, "admin", pk)))


# ---------------------------------------------------------------- students
@superadmin_required
def students(request):
    qs = (User.objects.filter(role=User.Role.STUDENT).select_related("student_profile__department")
          .annotate(n=Count("complaints")))
    q = request.GET.get("q", "").strip()
    state = request.GET.get("state", "")
    if q:
        qs = qs.filter(Q(full_name__icontains=q) | Q(username__icontains=q) | Q(email__icontains=q) |
                       Q(student_profile__enrollment_no__icontains=q))
    if state in ("active", "inactive"):
        qs = qs.filter(is_active=state == "active")
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(request, "superadmin/students.html", {"page": page, "q": q, "state": state,
                                                        "qs": query_string_without_page(request)})


@superadmin_required
@require_POST
def student_toggle(request, pk):
    user = get_object_or_404(User, pk=pk, role=User.Role.STUDENT)
    user.is_active = not user.is_active
    user.save(update_fields=["is_active"])
    audit(request, "STUDENT_TOGGLED", f"Student {user.username} {'activated' if user.is_active else 'deactivated'}",
          target=user)
    messages.success(request, f"{user.display_name} is now {'active' if user.is_active else 'deactivated'}.")
    return redirect(request.POST.get("next") or "superadmin:students")


@superadmin_required
@require_POST
def student_delete(request, pk):
    user = get_object_or_404(User, pk=pk, role=User.Role.STUDENT)
    username, name = user.username, user.display_name
    with transaction.atomic():
        n = user.complaints.count()
        audit(request, "STUDENT_DELETED", f"Student {username} ({name}) deleted with {n} complaint(s)",
              target=user, details={"complaints_deleted": n})
        # Complaint.student is PROTECT, so the student's complaints (and their timeline,
        # attachments and AI predictions, which cascade) are removed first.
        user.complaints.all().delete()
        user.delete()
    messages.success(request, f"Student {name} deleted" + (f" along with {n} complaint(s)." if n else "."))
    nxt = request.POST.get("next")
    if nxt and url_has_allowed_host_and_scheme(nxt, {request.get_host()}, request.is_secure()):
        return redirect(nxt)
    return redirect("superadmin:students")


# ---------------------------------------------------------------- settings
@superadmin_required
def settings_view(request):
    system = SystemSetting.load()
    form = SettingsForm(request.POST if request.POST.get("action") == "settings" else None, instance=system)
    domain_form = DomainForm(request.POST if request.POST.get("action") == "domain" else None)
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "settings" and form.is_valid():
            s = form.save(commit=False)
            s.updated_by = request.user
            s.save()
            audit(request, "SETTINGS_UPDATED", "System settings updated", details={"fields": form.changed_data})
            messages.success(request, "Settings saved.")
            return redirect("superadmin:settings")
        if action == "domain" and domain_form.is_valid():
            dom = AllowedEmailDomain.objects.create(domain=domain_form.cleaned_data["domain"])
            audit(request, "DOMAIN_ADDED", f"Allowed email domain @{dom.domain} added", target=dom)
            messages.success(request, f"@{dom.domain} added.")
            return redirect("superadmin:settings")
        if action in ("domain_toggle", "domain_delete"):
            dom = get_object_or_404(AllowedEmailDomain, pk=request.POST.get("pk"))
            if action == "domain_toggle":
                dom.is_active = not dom.is_active
                dom.save()
                audit(request, "DOMAIN_TOGGLED", f"Domain @{dom.domain} {'enabled' if dom.is_active else 'disabled'}",
                      target=dom)
            else:
                audit(request, "DOMAIN_REMOVED", f"Domain @{dom.domain} removed", target=dom)
                dom.delete()
            messages.success(request, "Domain list updated.")
            return redirect("superadmin:settings")
    return render(request, "superadmin/settings.html", {
        "form": form, "domain_form": domain_form, "domains": AllowedEmailDomain.objects.all()})


# ---------------------------------------------------------------- audit logs
@superadmin_required
def audit_logs(request):
    qs = AuditLog.objects.select_related("actor")
    q = request.GET.get("q", "").strip()
    action = request.GET.get("action", "")
    if q:
        qs = qs.filter(Q(actor_username__icontains=q) | Q(description__icontains=q) | Q(target_id__icontains=q))
    if action:
        qs = qs.filter(action=action)
    if request.GET.get("date_from"):
        qs = qs.filter(created_at__date__gte=request.GET["date_from"])
    if request.GET.get("date_to"):
        qs = qs.filter(created_at__date__lte=request.GET["date_to"])
    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    actions = AuditLog.objects.order_by("action").values_list("action", flat=True).distinct()
    return render(request, "superadmin/audit.html", {"page": page, "q": q, "action": action, "actions": actions,
                                                     "qs": query_string_without_page(request)})


# ---------------------------------------------------------------- AI model
@superadmin_required
def ai_view(request):
    if request.method == "POST" and request.POST.get("action") == "retrain":
        feedback = [{"text": f"{c.title}. {c.description}", "category": c.category, "priority": c.priority}
                    for c in Complaint.objects.filter(reviewed_at__isnull=False)]
        try:
            metrics = training.train_models(feedback=feedback, quick=True, log=lambda *_: None)
            predictor.reload_models()
            audit(request, "AI_RETRAINED", f"AI models retrained ({metrics['version']}) with {len(feedback)} "
                                           f"HOD-reviewed complaints", details={
                "category_f1": metrics["category"]["test"]["f1_macro"],
                "priority_f1": metrics["priority"]["test"]["f1_macro"]})
            messages.success(request, f"Models retrained in {metrics['training_seconds']} s using "
                                      f"{len(feedback)} HOD-reviewed complaints as extra training data.")
        except Exception as e:  # keep the old models if training fails
            messages.error(request, f"Retraining failed, previous models kept: {e}")
        return redirect("superadmin:ai")
    ctx = ai_context(request)
    ctx["feedback_available"] = Complaint.objects.filter(reviewed_at__isnull=False).count()
    return render(request, "shared/ai_model.html", {**ctx, "can_retrain": True, "show_tester": False})
