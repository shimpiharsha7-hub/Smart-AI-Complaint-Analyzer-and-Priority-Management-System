"""Automated tests for the AI Smart Complaint Analyzer & Priority System.

Run:  python manage.py test
"""
import io

from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import AdminProfile, StaffProfile, StudentProfile, User
from ai_engine import predictor, training
from core.models import AllowedEmailDomain, AuditLog, Department, Notification

from .models import AIPrediction, Complaint, ComplaintAssignment, ComplaintAttachment, Status

PW = "Str0ng!Passw0rd"


def png_bytes():
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (200, 30, 30)).save(buf, "PNG")
    return buf.getvalue()


@override_settings(LOGIN_OTP_ENABLED=False)  # OTP has its own tests below
class Fixture(TestCase):
    @classmethod
    def setUpTestData(cls):
        AllowedEmailDomain.objects.create(domain="college.edu")
        cls.ce = Department.objects.create(code="CE", name="Computer Engineering")
        cls.me = Department.objects.create(code="ME", name="Mechanical Engineering")

        def make(username, role, **kw):
            return User.objects.create_user(username, f"{username}@college.edu", PW, full_name=username.title(),
                                            role=role, **kw)

        cls.s1 = make("stud1", User.Role.STUDENT)
        cls.s2 = make("stud2", User.Role.STUDENT)
        StudentProfile.objects.create(user=cls.s1)
        StudentProfile.objects.create(user=cls.s2)
        cls.staff_ce = make("staffce", User.Role.STAFF)
        cls.staff_ce2 = make("staffce2", User.Role.STAFF)
        cls.staff_me = make("staffme", User.Role.STAFF)
        StaffProfile.objects.create(user=cls.staff_ce, employee_id="S1", department=cls.ce)
        StaffProfile.objects.create(user=cls.staff_ce2, employee_id="S2", department=cls.ce)
        StaffProfile.objects.create(user=cls.staff_me, employee_id="S3", department=cls.me)
        cls.admin_ce = make("admince", User.Role.ADMIN)
        cls.admin_me = make("adminme", User.Role.ADMIN)
        AdminProfile.objects.create(user=cls.admin_ce, employee_id="A1").departments.set([cls.ce])
        AdminProfile.objects.create(user=cls.admin_me, employee_id="A2").departments.set([cls.me])
        cls.sup = User.objects.create_superuser("root", "root@college.edu", PW)

    def setUp(self):
        cache.clear()

    def submit(self, user=None, title="Sparks from switch board in lab",
               desc="There are sparks coming from the switch board in lab 3 and a burning smell.", dept=None, **extra):
        self.client.force_login(user or self.s1)
        data = {"title": title, "description": desc, "department": (dept or self.ce).pk, **extra}
        return self.client.post(reverse("student:submit"), data)


# ------------------------------------------------------------------ authentication
class AuthTests(Fixture):
    def test_student_registration_with_allowed_domain(self):
        r = self.client.post(reverse("accounts:register"), {
            "full_name": "New Student", "username": "newstud", "email": "new@college.edu", "phone": "9876543210",
            "password1": PW, "password2": PW})
        self.assertRedirects(r, reverse("login") + "?portal=student")
        u = User.objects.get(username="newstud")
        self.assertEqual(u.role, "STUDENT")
        self.assertTrue(u.check_password(PW))
        self.assertNotEqual(u.password, PW)  # hashed
        self.assertTrue(StudentProfile.objects.filter(user=u).exists())

    def test_registration_rejects_other_domain_and_mismatch(self):
        r = self.client.post(reverse("accounts:register"), {
            "full_name": "X Y", "username": "xyuser", "email": "x@gmail.com", "phone": "9876543210",
            "password1": PW, "password2": PW + "x"})
        self.assertEqual(r.status_code, 200)
        form = r.context["form"]
        self.assertIn("email", form.errors)
        self.assertIn("password2", form.errors)
        self.assertFalse(User.objects.filter(username="xyuser").exists())

    def test_registration_rejects_weak_password_and_duplicate_username(self):
        r = self.client.post(reverse("accounts:register"), {
            "full_name": "X Y", "username": "stud1", "email": "z@college.edu", "phone": "12",
            "password1": "12345678", "password2": "12345678"})
        errs = r.context["form"].errors
        self.assertIn("username", errs)
        self.assertIn("password1", errs)
        self.assertIn("phone", errs)

    def test_login_logout_and_role_portal(self):
        r = self.client.post(reverse("login") + "?portal=student", {"username": "stud1", "password": PW,
                                                                     "portal": "student"})
        self.assertRedirects(r, reverse("student:dashboard"))
        self.assertTrue(AuditLog.objects.filter(action="LOGIN", actor=self.s1).exists())
        r = self.client.get(reverse("accounts:logout"))
        self.assertEqual(r.status_code, 405)  # logout only via POST (CSRF-protected)
        self.client.post(reverse("accounts:logout"))
        self.assertEqual(self.client.get(reverse("student:dashboard")).status_code, 302)

    def test_login_with_email(self):
        r = self.client.post(reverse("login"), {"username": "stud1@college.edu", "password": PW, "portal": "student"})
        self.assertRedirects(r, reverse("student:dashboard"))

    def test_wrong_portal_is_refused(self):
        r = self.client.post(reverse("login"), {"username": "stud1", "password": PW, "portal": "admin"})
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_lockout_after_failed_attempts(self):
        for _ in range(5):
            self.client.post(reverse("login"), {"username": "stud1", "password": "wrong", "portal": "student"})
        r = self.client.post(reverse("login"), {"username": "stud1", "password": PW, "portal": "student"})
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertContains(r, "Too many failed attempts")

    def test_deactivated_user_cannot_login_and_is_logged_out(self):
        self.client.force_login(self.s1)
        User.objects.filter(pk=self.s1.pk).update(is_active=False)
        r = self.client.get(reverse("student:dashboard"))
        self.assertEqual(r.status_code, 302)  # session no longer authenticates
        self.client.logout()
        r = self.client.post(reverse("login"), {"username": "stud1", "password": PW, "portal": "student"})
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertContains(r, "deactivated")

    def test_profile_cannot_change_protected_fields(self):
        self.client.force_login(self.s1)
        self.client.post(reverse("accounts:profile"), {"p-full_name": "Renamed", "p-phone": "9999999999",
                                                       "p-username": "hacker", "p-email": "h@x.com", "p-role": "ADMIN"})
        self.s1.refresh_from_db()
        self.assertEqual(self.s1.full_name, "Renamed")
        self.assertEqual((self.s1.username, self.s1.email, self.s1.role), ("stud1", "stud1@college.edu", "STUDENT"))

    def test_change_password_requires_current_password(self):
        self.client.force_login(self.s1)
        r = self.client.post(reverse("accounts:password_change"), {"old_password": "bad", "new_password1": "N3w!Passw0rd",
                                                                   "new_password2": "N3w!Passw0rd"})
        self.assertIn("old_password", r.context["form"].errors)
        self.client.post(reverse("accounts:password_change"), {"old_password": PW, "new_password1": "N3w!Passw0rd",
                                                               "new_password2": "N3w!Passw0rd"})
        self.s1.refresh_from_db()
        self.assertTrue(self.s1.check_password("N3w!Passw0rd"))

    def test_staff_cannot_self_register_page_has_no_role_choice(self):
        r = self.client.get(reverse("accounts:register"))
        self.assertNotContains(r, 'name="role"')


# ------------------------------------------------------------------ role permissions
class PermissionTests(Fixture):
    def test_role_areas_are_isolated(self):
        areas = {"STUDENT": "student:dashboard", "STAFF": "staff:dashboard", "ADMIN": "admin:dashboard",
                 "SUPERADMIN": "superadmin:dashboard"}
        users = {"STUDENT": self.s1, "STAFF": self.staff_ce, "ADMIN": self.admin_ce, "SUPERADMIN": self.sup}
        for role, user in users.items():
            self.client.force_login(user)
            for area_role, url in areas.items():
                code = self.client.get(reverse(url)).status_code
                self.assertEqual(code, 200 if role == area_role else 403, f"{role} -> {url}")

    def test_anonymous_redirected_to_login(self):
        r = self.client.get(reverse("admin:list"))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("login"), r.url)

    def test_student_cannot_see_other_students_complaint(self):
        self.submit(self.s1)
        c = Complaint.objects.get()
        self.client.force_login(self.s2)
        self.assertEqual(self.client.get(reverse("student:detail", args=[c.code])).status_code, 404)
        self.assertNotIn(c, self.client.get(reverse("student:list")).context["page"].object_list)

    def test_staff_only_sees_assigned_complaints(self):
        self.submit()
        c = Complaint.objects.get()
        self.client.force_login(self.staff_ce)
        self.assertEqual(self.client.get(reverse("staff:detail", args=[c.code])).status_code, 404)
        from . import services
        services.assign_complaint(None, c, self.staff_ce, self.admin_ce)
        self.assertEqual(self.client.get(reverse("staff:detail", args=[c.code])).status_code, 200)
        self.client.force_login(self.staff_ce2)
        self.assertEqual(self.client.get(reverse("staff:detail", args=[c.code])).status_code, 404)
        r = self.client.post(reverse("staff:detail", args=[c.code]), {"status": "RESOLVED", "message": "done done done"})
        self.assertEqual(r.status_code, 404)
        c.refresh_from_db()
        self.assertEqual(c.status, Status.ASSIGNED)

    def test_admin_limited_to_own_departments(self):
        self.submit(dept=self.ce)
        c = Complaint.objects.get()
        self.client.force_login(self.admin_me)
        self.assertEqual(self.client.get(reverse("admin:detail", args=[c.code])).status_code, 404)
        self.assertNotIn(c, self.client.get(reverse("admin:list")).context["page"].object_list)
        r = self.client.post(reverse("admin:detail", args=[c.code]), {"action": "assign", "assign-staff": self.staff_me.pk})
        self.assertEqual(r.status_code, 404)

    def test_superadmin_cannot_assign_complaints(self):
        self.submit()
        c = Complaint.objects.get()
        self.client.force_login(self.sup)
        self.assertEqual(self.client.get(reverse("admin:detail", args=[c.code])).status_code, 403)
        from django.core.exceptions import PermissionDenied
        from . import services
        with self.assertRaises(PermissionDenied):
            services.assign_complaint(None, c, self.staff_ce, self.sup)

    def test_attachment_download_is_authorised(self):
        self.submit(attachment=SimpleUploadedFile("p.png", png_bytes(), "image/png"))
        att = ComplaintAttachment.objects.get()
        self.client.force_login(self.s1)
        self.assertEqual(self.client.get(reverse("core:attachment", args=[att.pk])).status_code, 200)
        self.client.force_login(self.s2)
        self.assertEqual(self.client.get(reverse("core:attachment", args=[att.pk])).status_code, 404)
        self.client.force_login(self.admin_ce)
        self.assertEqual(self.client.get(reverse("core:attachment", args=[att.pk])).status_code, 200)
        self.client.force_login(self.admin_me)
        self.assertEqual(self.client.get(reverse("core:attachment", args=[att.pk])).status_code, 404)


# ------------------------------------------------------------------ complaint workflow + AI
class WorkflowTests(Fixture):
    def test_submission_runs_ai_and_saves_prediction(self):
        r = self.submit()
        c = Complaint.objects.get()
        self.assertRedirects(r, reverse("student:detail", args=[c.code]))
        self.assertRegex(c.code, r"^CMP-\d{4}-\d{5}$")
        ai = AIPrediction.objects.get(complaint=c)
        self.assertEqual(ai.predicted_category, "Electrical")
        self.assertEqual(ai.predicted_priority, "HIGH")
        self.assertAlmostEqual(sum(ai.category_probabilities.values()), 1.0, places=2)
        self.assertEqual((c.category, c.priority), (ai.predicted_category, ai.predicted_priority))
        self.assertEqual(c.status, Status.PENDING)
        self.assertEqual(c.updates.count(), 2)  # submitted + AI analysis

    def test_admin_notified_and_high_priority_emailed(self):
        self.submit()
        n = Notification.objects.get(recipient=self.admin_ce)
        self.assertIn("URGENT", n.title)
        self.assertFalse(Notification.objects.filter(recipient=self.admin_me).exists())
        self.assertTrue(any("admince@college.edu" in m.to for m in mail.outbox))

    def test_invalid_complaint_input(self):
        self.client.force_login(self.s1)
        r = self.client.post(reverse("student:submit"), {"title": "short", "description": "too short",
                                                         "department": ""})
        errs = r.context["form"].errors
        self.assertEqual(set(errs), {"title", "description", "department"})
        self.assertEqual(Complaint.objects.count(), 0)

    def test_inactive_department_not_selectable(self):
        self.me.is_active = False
        self.me.save()
        r = self.submit(dept=self.me)
        self.assertIn("department", r.context["form"].errors)

    def test_file_upload_validation(self):
        r = self.submit(attachment=SimpleUploadedFile("evil.exe", b"MZ....", "application/octet-stream"))
        self.assertIn("attachment", r.context["form"].errors)
        r = self.submit(attachment=SimpleUploadedFile("fake.png", b"not really an image", "image/png"))
        self.assertIn("attachment", r.context["form"].errors)
        r = self.submit(attachment=SimpleUploadedFile("fake.pdf", b"hello", "application/pdf"))
        self.assertIn("attachment", r.context["form"].errors)
        with override_settings(MAX_UPLOAD_MB=0):
            r = self.submit(attachment=SimpleUploadedFile("big.png", png_bytes(), "image/png"))
            self.assertIn("attachment", r.context["form"].errors)
        self.assertEqual(Complaint.objects.count(), 0)
        self.submit(attachment=SimpleUploadedFile("ok.pdf", b"%PDF-1.4 minimal", "application/pdf"))
        self.assertEqual(ComplaintAttachment.objects.get().content_type, "application/pdf")

    def test_assignment_by_admin_and_cross_department_prevention(self):
        self.submit()
        c = Complaint.objects.get()
        self.client.force_login(self.admin_ce)
        # staff of another department is not even a valid choice
        r = self.client.post(reverse("admin:detail", args=[c.code]), {"action": "assign", "assign-staff": self.staff_me.pk})
        self.assertIn("staff", r.context["assign_form"].errors)
        from django.core.exceptions import ValidationError
        from . import services
        with self.assertRaises(ValidationError):
            services.assign_complaint(None, c, self.staff_me, self.admin_ce)
        r = self.client.post(reverse("admin:detail", args=[c.code]), {"action": "assign", "assign-staff": self.staff_ce.pk,
                                                                      "assign-note": "check today"})
        self.assertRedirects(r, reverse("admin:detail", args=[c.code]))
        c.refresh_from_db()
        self.assertEqual((c.status, c.assigned_to), (Status.ASSIGNED, self.staff_ce))
        self.assertTrue(Notification.objects.filter(recipient=self.staff_ce, title__contains=c.code).exists())
        # reassignment keeps history with exactly one active assignment
        self.client.post(reverse("admin:detail", args=[c.code]), {"action": "assign", "assign-staff": self.staff_ce2.pk})
        self.assertEqual(ComplaintAssignment.objects.filter(complaint=c).count(), 2)
        self.assertEqual(ComplaintAssignment.objects.get(complaint=c, is_active=True).staff, self.staff_ce2)
        self.assertTrue(AuditLog.objects.filter(action="COMPLAINT_REASSIGNED").exists())

    def test_staff_status_workflow_and_student_tracking(self):
        from . import services
        self.submit()
        c = Complaint.objects.get()
        services.assign_complaint(None, c, self.staff_ce, self.admin_ce)
        self.client.force_login(self.staff_ce)
        url = reverse("staff:detail", args=[c.code])
        self.client.post(url, {"status": "", "message": "Electrician called."})
        self.client.post(url, {"status": "IN_PROGRESS", "message": "Working on it"})
        r = self.client.post(url, {"status": "RESOLVED", "message": "short"})  # remark too short
        self.assertTrue(r.context["form"].non_field_errors())
        self.client.post(url, {"status": "RESOLVED", "message": "Replaced the faulty switch board."})
        c.refresh_from_db()
        self.assertEqual(c.status, Status.RESOLVED)
        self.assertIsNotNone(c.resolved_at)
        # invalid transition from a closed state
        r = self.client.post(url, {"status": "IN_PROGRESS", "message": "again"})
        c.refresh_from_db()
        self.assertEqual(c.status, Status.RESOLVED)
        # student sees timeline and got notified
        self.client.force_login(self.s1)
        r = self.client.get(reverse("student:detail", args=[c.code]))
        self.assertContains(r, "Replaced the faulty switch board.")
        self.assertContains(r, "Electrician called.")
        self.assertTrue(Notification.objects.filter(recipient=self.s1, title__contains="Resolved").exists())

    def test_admin_override_keeps_original_prediction(self):
        self.submit()
        c = Complaint.objects.get()
        self.client.force_login(self.admin_ce)
        self.client.post(reverse("admin:detail", args=[c.code]), {"action": "review", "review-category": "Infrastructure",
                                                                  "review-priority": "LOW", "review-reason": "test"})
        c.refresh_from_db()
        self.assertEqual((c.category, c.priority), ("Infrastructure", "LOW"))
        self.assertTrue(c.category_overridden and c.priority_overridden)
        self.assertEqual(c.reviewed_by, self.admin_ce)
        self.assertEqual(c.ai_prediction.predicted_category, "Electrical")  # original untouched
        self.assertTrue(AuditLog.objects.filter(action="AI_OVERRIDE").exists())
        # internal review note hidden from the student
        self.client.force_login(self.s1)
        self.assertNotContains(self.client.get(reverse("student:detail", args=[c.code])), "Reason: test")

    def test_reopen(self):
        from . import services
        self.submit()
        c = Complaint.objects.get()
        services.assign_complaint(None, c, self.staff_ce, self.admin_ce)
        services.staff_update(None, c, self.staff_ce, "REJECTED", "Duplicate of an earlier complaint.")
        self.client.force_login(self.admin_ce)
        self.client.post(reverse("admin:detail", args=[c.code]), {"action": "reopen", "reopen-reason": "Not a duplicate after all."})
        c.refresh_from_db()
        self.assertEqual(c.status, Status.ASSIGNED)

    def test_filters_and_search(self):
        self.submit(title="Projector not working in room 204", desc="The projector in classroom 204 shows no signal.")
        self.submit()
        self.client.force_login(self.admin_ce)
        r = self.client.get(reverse("admin:list"), {"category": "Classroom"})
        self.assertEqual(len(r.context["page"].object_list), 1)
        r = self.client.get(reverse("admin:list"), {"q": "projector"})
        self.assertEqual(len(r.context["page"].object_list), 1)
        r = self.client.get(reverse("admin:list"), {"priority": "HIGH", "date_from": "2000-01-01"})
        self.assertTrue(all(x.priority == "HIGH" for x in r.context["page"].object_list))


# ------------------------------------------------------------------ reports
class ReportTests(Fixture):
    def test_reports_and_exports(self):
        from . import services
        self.submit()
        c = Complaint.objects.get()
        services.assign_complaint(None, c, self.staff_ce, self.admin_ce)
        services.staff_update(None, c, self.staff_ce, "RESOLVED", "Fixed the wiring completely.")
        self.client.force_login(self.admin_ce)
        r = self.client.get(reverse("admin:reports"))
        rep = r.context["rep"]
        self.assertEqual(rep["total"], 1)
        self.assertEqual(rep["status"]["Resolved"], 1)
        self.assertEqual(rep["staff"][0]["resolved"], 1)
        for url, ctype, magic in [(reverse("admin:reports") + "?export=pdf", "application/pdf", b"%PDF"),
                                  (reverse("admin:reports") + "?export=xlsx", "spreadsheetml", b"PK"),
                                  (reverse("admin:list") + "?export=pdf", "application/pdf", b"%PDF"),
                                  (reverse("admin:list") + "?export=xlsx", "spreadsheetml", b"PK")]:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200)
            self.assertIn(ctype, r["Content-Type"])
            self.assertTrue(r.content.startswith(magic))

    def test_admin_report_scoped_to_department(self):
        self.submit(dept=self.ce)
        self.client.force_login(self.admin_me)
        self.assertEqual(self.client.get(reverse("admin:reports")).context["rep"]["total"], 0)


# ------------------------------------------------------------------ super admin
class SuperAdminTests(Fixture):
    def test_department_crud_and_duplicate_prevention(self):
        self.client.force_login(self.sup)
        r = self.client.post(reverse("superadmin:department_add"), {"code": "civ", "name": "Civil", "is_active": "on"})
        self.assertRedirects(r, reverse("superadmin:departments"))
        self.assertEqual(Department.objects.get(name="Civil").code, "CIV")
        r = self.client.post(reverse("superadmin:department_add"), {"code": "CE2", "name": "computer engineering"})
        self.assertIn("name", r.context["form"].errors)
        d = Department.objects.get(code="CIV")
        self.client.post(reverse("superadmin:department_toggle", args=[d.pk]))
        d.refresh_from_db()
        self.assertFalse(d.is_active)

    def test_create_staff_with_temp_password_forced_change(self):
        self.client.force_login(self.sup)
        r = self.client.post(reverse("superadmin:staff_add"), {
            "full_name": "New Staff", "username": "newstaff", "email": "ns@college.edu", "phone": "9876543210",
            "employee_id": "e100", "designation": "Electrician", "department": self.ce.pk, "is_active": "on"})
        self.assertRedirects(r, reverse("superadmin:staff"), fetch_redirect_response=False)
        u = User.objects.get(username="newstaff")
        self.assertEqual(u.role, "STAFF")
        self.assertTrue(u.must_change_password)
        self.assertEqual(u.staff_profile.department, self.ce)
        creds = self.client.get(reverse("superadmin:staff")).context["credentials"]
        self.assertEqual(creds["username"], "newstaff")
        # first login is forced to the password page
        c2 = self.client_class()
        c2.force_login(u)
        r = c2.get(reverse("staff:dashboard"))
        self.assertRedirects(r, reverse("accounts:password_change"))

    def test_create_admin_with_departments_and_reset(self):
        self.client.force_login(self.sup)
        self.client.post(reverse("superadmin:admin_add"), {
            "full_name": "New Hod", "username": "newhod", "email": "hod@college.edu", "employee_id": "h1",
            "departments": [self.ce.pk, self.me.pk], "is_active": "on"})
        u = User.objects.get(username="newhod")
        self.assertEqual(set(u.admin_department_ids()), {self.ce.pk, self.me.pk})
        old = u.password
        self.client.post(reverse("superadmin:admin_reset", args=[u.pk]))
        u.refresh_from_db()
        self.assertNotEqual(u.password, old)
        self.assertTrue(AuditLog.objects.filter(action="CREDENTIALS_RESET").exists())

    def test_toggle_student_and_domains(self):
        self.client.force_login(self.sup)
        self.client.post(reverse("superadmin:student_toggle", args=[self.s2.pk]))
        self.s2.refresh_from_db()
        self.assertFalse(self.s2.is_active)
        self.client.post(reverse("superadmin:settings"), {"action": "domain", "domain": "@New.Edu.In"})
        self.assertTrue(AllowedEmailDomain.objects.filter(domain="new.edu.in").exists())
        r = self.client.post(reverse("superadmin:settings"), {"action": "domain", "domain": "not a domain"})
        self.assertIn("domain", r.context["domain_form"].errors)

    def test_settings_validation(self):
        self.client.force_login(self.sup)
        r = self.client.post(reverse("superadmin:settings"), {
            "action": "settings", "college_name": "X College", "college_short_name": "XC",
            "sla_high_hours": 100, "sla_medium_hours": 10, "sla_low_hours": 5})
        self.assertTrue(r.context["form"].non_field_errors())

    def test_audit_log_page(self):
        self.client.force_login(self.sup)
        AuditLog.objects.create(action="TEST", description="hello world", actor_username="x")
        r = self.client.get(reverse("superadmin:audit"), {"q": "hello"})
        self.assertContains(r, "hello world")


class DeleteTests(Fixture):
    def test_delete_student_removes_their_complaints(self):
        self.submit()
        self.client.force_login(self.sup)
        r = self.client.post(reverse("superadmin:student_delete", args=[self.s1.pk]))
        self.assertRedirects(r, reverse("superadmin:students"), fetch_redirect_response=False)
        self.assertFalse(User.objects.filter(pk=self.s1.pk).exists())
        self.assertFalse(Complaint.objects.exists())
        self.assertTrue(AuditLog.objects.filter(action="STUDENT_DELETED").exists())

    def test_delete_staff_returns_open_complaints_to_pending(self):
        self.submit()
        c = Complaint.objects.get()
        self.client.force_login(self.admin_ce)
        self.client.post(reverse("admin:detail", args=[c.code]), {"action": "assign", "assign-staff": self.staff_ce.pk})
        self.client.force_login(self.sup)
        self.client.post(reverse("superadmin:staff_delete", args=[self.staff_ce.pk]))
        self.assertFalse(User.objects.filter(pk=self.staff_ce.pk).exists())
        c.refresh_from_db()
        self.assertEqual((c.status, c.assigned_to), (Status.PENDING, None))

    def test_delete_hod(self):
        self.client.force_login(self.sup)
        self.client.post(reverse("superadmin:admin_delete", args=[self.admin_me.pk]))
        self.assertFalse(User.objects.filter(pk=self.admin_me.pk).exists())
        self.assertTrue(Department.objects.filter(pk=self.me.pk).exists())

    def test_delete_department_only_when_empty(self):
        self.client.force_login(self.sup)
        self.client.post(reverse("superadmin:department_delete", args=[self.me.pk]))  # has staff
        self.assertTrue(Department.objects.filter(pk=self.me.pk).exists())
        empty = Department.objects.create(code="CIV", name="Civil")
        self.client.post(reverse("superadmin:department_delete", args=[empty.pk]))
        self.assertFalse(Department.objects.filter(pk=empty.pk).exists())

    def test_delete_requires_post_and_superadmin(self):
        self.client.force_login(self.sup)
        self.assertEqual(self.client.get(reverse("superadmin:student_delete", args=[self.s1.pk])).status_code, 405)
        self.client.force_login(self.admin_ce)
        self.client.post(reverse("superadmin:student_delete", args=[self.s1.pk]))
        self.assertTrue(User.objects.filter(pk=self.s1.pk).exists())


@override_settings(LOGIN_OTP_ENABLED=True, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class OTPLoginTests(Fixture):
    def _login(self, username="stud1", portal="student"):
        return self.client.post(reverse("login"), {"username": username, "password": PW, "portal": portal})

    def _code(self):
        import re
        return re.search(r"\b(\d{6})\b", mail.outbox[-1].body).group(1)

    def test_password_then_code_logs_in(self):
        r = self._login()
        self.assertRedirects(r, reverse("accounts:verify_otp"))
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(mail.outbox[-1].to, ["stud1@college.edu"])
        r = self.client.post(reverse("accounts:verify_otp"), {"code": self._code()})
        self.assertRedirects(r, reverse("student:dashboard"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.s1.pk)

    def test_wrong_code_three_times_locks(self):
        self._login("staffce", "staff")
        for _ in range(3):
            self.client.post(reverse("accounts:verify_otp"), {"code": "000000"})
        self.assertNotIn("_auth_user_id", self.client.session)
        r = self.client.get(reverse("accounts:verify_otp"))
        self.assertRedirects(r, reverse("login"), fetch_redirect_response=False)

    def test_registration_requires_email_code(self):
        data = {"full_name": "New Student", "username": "newstud", "email": "newstud@college.edu",
                "phone": "9876543210", "password1": PW, "password2": PW}
        r = self.client.post(reverse("accounts:register"), data)
        self.assertRedirects(r, reverse("accounts:register_verify"))
        self.assertFalse(User.objects.filter(username="newstud").exists())  # not created yet
        self.assertEqual(mail.outbox[-1].to, ["newstud@college.edu"])
        r = self.client.post(reverse("accounts:register_verify"), {"code": self._code()})
        self.assertRedirects(r, reverse("login") + "?portal=student", fetch_redirect_response=False)
        u = User.objects.get(username="newstud")
        self.assertTrue(u.check_password(PW))
        self.assertEqual(u.role, "STUDENT")

    def test_hod_needs_otp_superadmin_does_not(self):
        self.assertRedirects(self._login("admince", "admin"), reverse("accounts:verify_otp"))
        self.client.logout()
        cache.clear()
        r = self._login("root", "superadmin")
        self.assertRedirects(r, reverse("superadmin:dashboard"), fetch_redirect_response=False)


# ------------------------------------------------------------------ ML engine
class AIEngineTests(TestCase):
    def test_predictions_are_valid_and_probabilistic(self):
        res = predictor.analyze("WiFi down", "The WiFi in the hostel has no internet since yesterday.")
        self.assertIn(res["category"], training.CATEGORIES)
        self.assertIn(res["priority"], training.PRIORITIES)
        self.assertAlmostEqual(sum(res["priority_probabilities"].values()), 1.0, places=2)
        self.assertEqual(res["category"], "Internet / Network")

    def test_safety_issue_gets_high_priority(self):
        res = predictor.analyze("Live wire", "Live wires are hanging open near the lab door, someone can get a shock.")
        self.assertEqual(res["category"], "Electrical")
        self.assertEqual(res["priority"], "HIGH")

    def test_minor_issue_gets_low_priority(self):
        res = predictor.analyze("Wall paint", "The wall paint is peeling a little. It is a minor inconvenience, not urgent.")
        self.assertEqual(res["priority"], "LOW")

    def test_metrics_are_recorded(self):
        m = predictor.get_metrics()
        for task in ("category", "priority"):
            t = m[task]["test"]
            for k in ("accuracy", "precision_macro", "recall_macro", "f1_macro", "confusion_matrix"):
                self.assertIn(k, t)
            n = len(t["labels"])
            self.assertEqual(len(t["confusion_matrix"]), n)
            self.assertEqual(sum(map(sum, t["confusion_matrix"])), m[task]["test_rows"])
        self.assertIn("SYNTHETIC", m["dataset"]["type"])

    def test_grouped_split_has_no_leakage(self):
        rows = training.load_dataset()
        train, test, held = training.grouped_split(rows)
        self.assertFalse({r["issue_id"] for r in train} & {r["issue_id"] for r in test})
        self.assertEqual({r["category"] for r in test}, set(training.CATEGORIES))

    def test_preprocessing(self):
        from ai_engine.textproc import tokenize
        toks = tokenize("The taps are NOT working and water is leaking in Room 204!")
        self.assertIn("not", toks)        # negation kept
        self.assertNotIn("the", toks)     # stop word removed
        self.assertIn("leak", toks)       # stemmed
        self.assertIn("num", toks)        # digits normalised
