"""Business rules for complaints. Views call these; they validate permissions again so
the rules hold no matter which view or test calls them."""
import logging

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from ai_engine import predictor
from core.models import Notification
from core.services import audit, notify

from .models import (STAFF_TRANSITIONS, AIPrediction, Complaint, ComplaintAssignment, ComplaintAttachment,
                     ComplaintUpdate, Status, attachment_sha256)

log = logging.getLogger(__name__)


def _admins_for(department):
    return User.objects.filter(role=User.Role.ADMIN, is_active=True, admin_profile__departments=department)


def _links(c):
    return {
        "student": reverse("student:detail", args=[c.code]),
        "staff": reverse("staff:detail", args=[c.code]),
        "admin": reverse("admin:detail", args=[c.code]),
    }


@transaction.atomic
def submit_complaint(request, student, title, description, department, upload=None):
    try:
        result = predictor.analyze(title, description)
    except Exception:
        log.exception("AI analysis failed; complaint saved for manual review")
        result = None

    complaint = Complaint.objects.create(
        student=student, department=department, title=title, description=description,
        category=result["category"] if result else "Other",
        priority=result["priority"] if result else "MEDIUM",
    )
    ComplaintUpdate.objects.create(complaint=complaint, author=student, kind=ComplaintUpdate.Kind.SUBMITTED,
                                   new_status=Status.PENDING, message="Complaint submitted.")
    if result:
        AIPrediction.objects.create(
            complaint=complaint,
            predicted_category=result["category"], category_confidence=result["category_confidence"],
            predicted_priority=result["priority"], priority_confidence=result["priority_confidence"],
            category_probabilities=result["category_probabilities"],
            priority_probabilities=result["priority_probabilities"],
            key_terms={"category": result["category_terms"], "priority": result["priority_terms"]},
            model_version=result["model_version"],
        )
        ComplaintUpdate.objects.create(
            complaint=complaint, kind=ComplaintUpdate.Kind.AI,
            message=f"AI analysis: category {result['category']} ({result['category_confidence']:.0%}), "
                    f"priority {result['priority']} ({result['priority_confidence']:.0%}).")
    else:
        ComplaintUpdate.objects.create(complaint=complaint, kind=ComplaintUpdate.Kind.AI, visible_to_student=False,
                                       message="AI analysis unavailable; defaults applied, admin review required.")

    if upload is not None:
        data = upload.read()
        ComplaintAttachment.objects.create(complaint=complaint, file_name=upload.name[:200],
                                           content_type=upload.validated_content_type, size=len(data),
                                           sha256=attachment_sha256(data), data=data, uploaded_by=student)

    links = _links(complaint)
    high = complaint.priority == "HIGH"
    for admin in _admins_for(department):
        notify(admin, f"{'URGENT: ' if high else ''}New {complaint.get_priority_display().lower()} priority "
                      f"complaint {complaint.code}",
               f"{complaint.title} ({complaint.category}, {department.name})", links["admin"],
               Notification.Level.DANGER if high else Notification.Level.INFO, email=high)
    notify(student, f"Complaint {complaint.code} received",
           f"Your complaint was submitted and analysed. Category: {complaint.category}, priority: "
           f"{complaint.get_priority_display()}.", links["student"], Notification.Level.SUCCESS)
    audit(request, "COMPLAINT_SUBMITTED", f"Complaint {complaint.code} submitted", target=complaint,
          details={"ai": bool(result), "category": complaint.category, "priority": complaint.priority})
    return complaint


def _require_admin_scope(admin, complaint):
    if not admin.is_admin_hod or complaint.department_id not in admin.admin_department_ids():
        raise PermissionDenied("Only an HOD of this complaint's department can do this.")


@transaction.atomic
def assign_complaint(request, complaint, staff, admin, note=""):
    _require_admin_scope(admin, complaint)
    if not complaint.is_open:
        raise ValidationError("Closed complaints cannot be assigned. Reopen it first.")
    if staff.role != User.Role.STAFF or not staff.is_active:
        raise ValidationError("Complaints can only be assigned to active staff accounts.")
    profile = getattr(staff, "staff_profile", None)
    if profile is None or profile.department_id != complaint.department_id:
        raise ValidationError("Staff member must belong to the complaint's department.")
    if complaint.assigned_to_id == staff.id:
        raise ValidationError("The complaint is already assigned to this staff member.")

    previous = complaint.assigned_to
    ComplaintAssignment.objects.filter(complaint=complaint, is_active=True).update(is_active=False)
    ComplaintAssignment.objects.create(complaint=complaint, staff=staff, assigned_by=admin, note=note[:300])
    old = complaint.status
    complaint.assigned_to = staff
    complaint.status = Status.ASSIGNED
    complaint.save(update_fields=["assigned_to", "status", "updated_at"])
    verb = "Reassigned" if previous else "Assigned"
    ComplaintUpdate.objects.create(
        complaint=complaint, author=admin, kind=ComplaintUpdate.Kind.ASSIGNED, old_status=old,
        new_status=Status.ASSIGNED,
        message=f"{verb} to {staff.display_name}" + (f" ({profile.designation})" if profile.designation else "")
                + (f". Note: {note}" if note else "."))

    links = _links(complaint)
    notify(staff, f"New complaint assigned: {complaint.code}",
           f"{complaint.title} · priority {complaint.get_priority_display()}", links["staff"],
           Notification.Level.DANGER if complaint.priority == "HIGH" else Notification.Level.INFO, email=True)
    if previous and previous != staff:
        notify(previous, f"Complaint {complaint.code} reassigned",
               "This complaint has been reassigned to another staff member.", "", Notification.Level.WARNING)
    notify(complaint.student, f"Complaint {complaint.code} assigned",
           f"Your complaint has been assigned to {staff.display_name}.", links["student"], email=True)
    audit(request, "COMPLAINT_REASSIGNED" if previous else "COMPLAINT_ASSIGNED",
          f"{complaint.code} {verb.lower()} to {staff.username}", target=complaint,
          details={"staff": staff.username, "previous": previous.username if previous else None})


@transaction.atomic
def staff_update(request, complaint, staff, new_status, message):
    if complaint.assigned_to_id != staff.id:
        raise PermissionDenied("This complaint is not assigned to you.")
    message = (message or "").strip()
    if not new_status:
        if not message:
            raise ValidationError("Write a work update or choose a new status.")
        ComplaintUpdate.objects.create(complaint=complaint, author=staff, kind=ComplaintUpdate.Kind.COMMENT,
                                       message=message)
        notify(complaint.student, f"Update on {complaint.code}", message[:200], _links(complaint)["student"])
        audit(request, "WORK_UPDATE", f"Work update added on {complaint.code}", target=complaint)
        return
    allowed = STAFF_TRANSITIONS.get(complaint.status, [])
    if new_status not in allowed:
        raise ValidationError(f"Cannot change status from {complaint.get_status_display()} to "
                              f"{Status(new_status).label}.")
    if new_status in (Status.RESOLVED, Status.REJECTED) and len(message) < 10:
        raise ValidationError("Describe the resolution or the reason for rejection (at least 10 characters).")
    old = complaint.status
    complaint.status = new_status
    complaint.resolved_at = timezone.now() if new_status == Status.RESOLVED else None
    complaint.save(update_fields=["status", "resolved_at", "updated_at"])
    ComplaintUpdate.objects.create(complaint=complaint, author=staff, kind=ComplaintUpdate.Kind.STATUS,
                                   old_status=old, new_status=new_status, message=message)
    label = Status(new_status).label
    notify(complaint.student, f"Complaint {complaint.code} is now {label}", message[:200] or f"Status: {label}",
           _links(complaint)["student"],
           Notification.Level.SUCCESS if new_status == Status.RESOLVED else Notification.Level.INFO, email=True)
    if new_status == Status.REJECTED:
        for admin in _admins_for(complaint.department):
            notify(admin, f"{complaint.code} rejected by staff", message[:200], _links(complaint)["admin"],
                   Notification.Level.WARNING)
    audit(request, "STATUS_CHANGED", f"{complaint.code}: {Status(old).label} → {label}", target=complaint,
          details={"from": old, "to": new_status})


@transaction.atomic
def review_prediction(request, complaint, admin, category, priority, reason=""):
    _require_admin_scope(admin, complaint)
    ai = getattr(complaint, "ai_prediction", None)
    old = (complaint.category, complaint.priority)
    complaint.category = category
    complaint.priority = priority
    complaint.category_overridden = bool(ai) and category != ai.predicted_category or (not ai)
    complaint.priority_overridden = bool(ai) and priority != ai.predicted_priority or (not ai)
    complaint.reviewed_by = admin
    complaint.reviewed_at = timezone.now()
    complaint.save()
    changed = old != (category, priority)
    msg = (f"Admin {'corrected' if changed else 'confirmed'} classification: {category} / "
           f"{complaint.get_priority_display()}" + (f". Reason: {reason}" if reason else "."))
    ComplaintUpdate.objects.create(complaint=complaint, author=admin, kind=ComplaintUpdate.Kind.REVIEW,
                                   message=msg, visible_to_student=False)
    if changed and priority == "HIGH" and old[1] != "HIGH" and complaint.assigned_to:
        notify(complaint.assigned_to, f"{complaint.code} escalated to HIGH priority", reason,
               _links(complaint)["staff"], Notification.Level.DANGER, email=True)
    audit(request, "AI_OVERRIDE" if changed else "AI_CONFIRMED", msg, target=complaint,
          details={"before": list(old), "after": [category, priority],
                   "ai": [ai.predicted_category, ai.predicted_priority] if ai else None})


@transaction.atomic
def reopen_complaint(request, complaint, admin, reason):
    _require_admin_scope(admin, complaint)
    if complaint.is_open:
        raise ValidationError("Complaint is already open.")
    if len((reason or "").strip()) < 10:
        raise ValidationError("Give a reason for reopening (at least 10 characters).")
    old = complaint.status
    complaint.status = Status.ASSIGNED if complaint.assigned_to else Status.PENDING
    complaint.resolved_at = None
    complaint.save(update_fields=["status", "resolved_at", "updated_at"])
    ComplaintUpdate.objects.create(complaint=complaint, author=admin, kind=ComplaintUpdate.Kind.STATUS,
                                   old_status=old, new_status=complaint.status, message=f"Reopened: {reason}")
    links = _links(complaint)
    notify(complaint.student, f"Complaint {complaint.code} reopened", reason, links["student"], email=True)
    if complaint.assigned_to:
        notify(complaint.assigned_to, f"Complaint {complaint.code} reopened", reason, links["staff"],
               Notification.Level.WARNING, email=True)
    audit(request, "COMPLAINT_REOPENED", f"{complaint.code} reopened", target=complaint, details={"reason": reason})
