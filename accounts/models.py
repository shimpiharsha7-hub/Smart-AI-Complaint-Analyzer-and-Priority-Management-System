from django.contrib.auth.models import AbstractUser, UserManager
from django.core.validators import RegexValidator
from django.db import models
from django.db.models.functions import Lower

phone_validator = RegexValidator(r"^\+?\d{10,15}$", "Enter a valid phone number (10-15 digits, optional +).")


class AppUserManager(UserManager):
    def create_superuser(self, username, email=None, password=None, **extra):
        extra.setdefault("role", User.Role.SUPERADMIN)
        extra.setdefault("full_name", username)
        return super().create_superuser(username, email, password, **extra)


class User(AbstractUser):
    class Role(models.TextChoices):
        STUDENT = "STUDENT", "Student"
        STAFF = "STAFF", "Staff"
        ADMIN = "ADMIN", "HOD"
        SUPERADMIN = "SUPERADMIN", "Super Admin"

    full_name = models.CharField(max_length=150)
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=16, blank=True, validators=[phone_validator])
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.STUDENT, db_index=True)
    must_change_password = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = AppUserManager()
    REQUIRED_FIELDS = ["email"]

    class Meta:
        ordering = ["full_name", "username"]
        constraints = [models.UniqueConstraint(Lower("email"), name="unique_user_email_ci")]

    def __str__(self):
        return f"{self.display_name} ({self.username})"

    @property
    def display_name(self):
        return self.full_name or self.username

    def get_full_name(self):
        return self.display_name

    @property
    def initials(self):
        parts = self.display_name.split()
        return ("".join(p[0] for p in parts[:2]) or self.username[:2]).upper()

    is_student = property(lambda self: self.role == self.Role.STUDENT)
    is_staff_member = property(lambda self: self.role == self.Role.STAFF)
    is_admin_hod = property(lambda self: self.role == self.Role.ADMIN)
    is_super_admin = property(lambda self: self.role == self.Role.SUPERADMIN)

    def admin_department_ids(self):
        if not self.is_admin_hod or not hasattr(self, "admin_profile"):
            return []
        return list(self.admin_profile.departments.values_list("id", flat=True))


class StudentProfile(models.Model):
    YEAR_CHOICES = [(1, "1st year"), (2, "2nd year"), (3, "3rd year"), (4, "4th year")]
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="student_profile")
    enrollment_no = models.CharField(max_length=30, unique=True, null=True, blank=True)
    department = models.ForeignKey("core.Department", on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="students")
    year_of_study = models.PositiveSmallIntegerField(choices=YEAR_CHOICES, null=True, blank=True)

    def __str__(self):
        return f"Student: {self.user.username}"


class StaffProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="staff_profile")
    employee_id = models.CharField(max_length=30, unique=True)
    department = models.ForeignKey("core.Department", on_delete=models.PROTECT, related_name="staff_members")
    designation = models.CharField(max_length=100, blank=True)

    def __str__(self):
        return f"Staff: {self.user.username} ({self.department.code})"


class AdminProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="admin_profile")
    employee_id = models.CharField(max_length=30, unique=True)
    departments = models.ManyToManyField("core.Department", related_name="admins")
    designation = models.CharField(max_length=100, blank=True, default="Head of Department")

    def __str__(self):
        return f"Admin: {self.user.username}"
