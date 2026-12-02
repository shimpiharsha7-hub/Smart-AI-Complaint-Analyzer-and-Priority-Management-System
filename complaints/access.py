"""Server-side data scoping. Every complaint query in a view starts from one of these,
so a user can never load a record outside their scope (they get a 404)."""
from django.shortcuts import get_object_or_404

from .models import Complaint

BASE = Complaint.objects.select_related("student", "department", "assigned_to", "ai_prediction")


def student_complaints(user):
    return BASE.filter(student=user)


def staff_complaints(user):
    return BASE.filter(assigned_to=user)


def admin_complaints(user):
    return BASE.filter(department_id__in=user.admin_department_ids())


def get_for_user(user, code):
    if user.is_student:
        qs = student_complaints(user)
    elif user.is_staff_member:
        qs = staff_complaints(user)
    elif user.is_admin_hod:
        qs = admin_complaints(user)
    else:
        qs = Complaint.objects.none()
    return get_object_or_404(qs, code=code)


def can_view(user, complaint):
    if user.is_student:
        return complaint.student_id == user.id
    if user.is_staff_member:
        return complaint.assigned_to_id == user.id
    if user.is_admin_hod:
        return complaint.department_id in user.admin_department_ids()
    return False
