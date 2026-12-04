from django.urls import path

from . import views as v

app_name = "superadmin"

urlpatterns = [
    path("", v.dashboard, name="dashboard"),
    path("departments/", v.departments, name="departments"),
    path("departments/add/", v.department_form, name="department_add"),
    path("departments/<int:pk>/edit/", v.department_form, name="department_edit"),
    path("departments/<int:pk>/toggle/", v.department_toggle, name="department_toggle"),
    path("departments/<int:pk>/delete/", v.department_delete, name="department_delete"),
    path("staff/", v.staff_list, name="staff"),
    path("staff/add/", v.staff_add, name="staff_add"),
    path("staff/<int:pk>/edit/", v.staff_edit, name="staff_edit"),
    path("staff/<int:pk>/toggle/", v.staff_toggle, name="staff_toggle"),
    path("staff/<int:pk>/reset/", v.staff_reset, name="staff_reset"),
    path("staff/<int:pk>/delete/", v.staff_delete, name="staff_delete"),
    path("admins/", v.admin_list, name="admins"),
    path("admins/add/", v.admin_add, name="admin_add"),
    path("admins/<int:pk>/edit/", v.admin_edit, name="admin_edit"),
    path("admins/<int:pk>/toggle/", v.admin_toggle, name="admin_toggle"),
    path("admins/<int:pk>/reset/", v.admin_reset, name="admin_reset"),
    path("admins/<int:pk>/delete/", v.admin_delete, name="admin_delete"),
    path("students/", v.students, name="students"),
    path("students/<int:pk>/toggle/", v.student_toggle, name="student_toggle"),
    path("students/<int:pk>/delete/", v.student_delete, name="student_delete"),
    path("settings/", v.settings_view, name="settings"),
    path("audit-logs/", v.audit_logs, name="audit"),
    path("ai/", v.ai_view, name="ai"),
]
