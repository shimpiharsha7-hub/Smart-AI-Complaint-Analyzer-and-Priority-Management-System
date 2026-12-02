import hashlib

from django.conf import settings
from django.db import models, transaction
from django.utils import timezone

CATEGORY_CHOICES = [(c, c) for c in [
    "Infrastructure", "Electrical", "Water Supply", "Computer Laboratory", "Classroom", "Canteen",
    "Sanitation", "Library", "Internet / Network", "Transportation", "Other"]]


class Priority(models.TextChoices):
    HIGH = "HIGH", "High"
    MEDIUM = "MEDIUM", "Medium"
    LOW = "LOW", "Low"


class Status(models.TextChoices):
    PENDING = "PENDING", "Pending"
    ASSIGNED = "ASSIGNED", "Assigned"
    IN_PROGRESS = "IN_PROGRESS", "In Progress"
    RESOLVED = "RESOLVED", "Resolved"
    REJECTED = "REJECTED", "Rejected"


OPEN_STATUSES = [Status.PENDING, Status.ASSIGNED, Status.IN_PROGRESS]
CLOSED_STATUSES = [Status.RESOLVED, Status.REJECTED]

# Status changes a staff member may make on a complaint assigned to them.
STAFF_TRANSITIONS = {
    Status.ASSIGNED: [Status.IN_PROGRESS, Status.RESOLVED, Status.REJECTED],
    Status.IN_PROGRESS: [Status.RESOLVED, Status.REJECTED],
}


class Complaint(models.Model):
    code = models.CharField(max_length=24, unique=True, editable=False, blank=True)
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="complaints")
    department = models.ForeignKey("core.Department", on_delete=models.PROTECT, related_name="complaints")
    title = models.CharField(max_length=150)
    description = models.TextField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)

    # Final values used for management. Initialised from the AI prediction and can be
    # corrected by an Admin; the original prediction is kept untouched in AIPrediction.
    category = models.CharField(max_length=40, choices=CATEGORY_CHOICES, db_index=True)
    priority = models.CharField(max_length=10, choices=Priority.choices, db_index=True)
    category_overridden = models.BooleanField(default=False)
    priority_overridden = models.BooleanField(default=False)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="reviewed_complaints")
    reviewed_at = models.DateTimeField(null=True, blank=True)

    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="assigned_complaints")
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["department", "status"]), models.Index(fields=["priority", "status"])]

    def __str__(self):
        return f"{self.code} {self.title}"

    def save(self, *args, **kwargs):
        creating = self.pk is None
        with transaction.atomic():
            super().save(*args, **kwargs)
            if creating and not self.code:
                self.code = f"CMP-{self.created_at:%Y}-{self.pk:05d}"
                super().save(update_fields=["code"])

    @property
    def is_open(self):
        return self.status in OPEN_STATUSES

    @property
    def is_reviewed(self):
        return self.reviewed_at is not None

    def sla_deadline(self, settings_obj=None):
        from core.models import SystemSetting
        s = settings_obj or SystemSetting.load()
        return self.created_at + timezone.timedelta(hours=s.sla_hours(self.priority))

    def is_overdue(self, settings_obj=None):
        return self.is_open and timezone.now() > self.sla_deadline(settings_obj)

    @property
    def resolution_hours(self):
        if self.resolved_at:
            return round((self.resolved_at - self.created_at).total_seconds() / 3600, 1)
        return None


class AIPrediction(models.Model):
    """The original, unmodified output of the ML models for a complaint."""
    complaint = models.OneToOneField(Complaint, on_delete=models.CASCADE, related_name="ai_prediction")
    predicted_category = models.CharField(max_length=40, choices=CATEGORY_CHOICES)
    category_confidence = models.FloatField()
    predicted_priority = models.CharField(max_length=10, choices=Priority.choices)
    priority_confidence = models.FloatField()
    category_probabilities = models.JSONField(default=dict)
    priority_probabilities = models.JSONField(default=dict)
    key_terms = models.JSONField(default=dict, blank=True)
    model_version = models.CharField(max_length=120)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"AI {self.complaint.code}: {self.predicted_category}/{self.predicted_priority}"


def attachment_sha256(data):
    return hashlib.sha256(data).hexdigest()


class ComplaintAttachment(models.Model):
    """Files are kept in the database so they survive redeploys on Render's free tier."""
    complaint = models.ForeignKey(Complaint, on_delete=models.CASCADE, related_name="attachments")
    file_name = models.CharField(max_length=200)
    content_type = models.CharField(max_length=100)
    size = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    data = models.BinaryField()
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.file_name

    @property
    def is_image(self):
        return self.content_type.startswith("image/")


class ComplaintAssignment(models.Model):
    complaint = models.ForeignKey(Complaint, on_delete=models.CASCADE, related_name="assignments")
    staff = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="assignment_records")
    assigned_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
                                    related_name="assignments_made")
    note = models.CharField(max_length=300, blank=True)
    is_active = models.BooleanField(default=True)
    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-assigned_at"]
        constraints = [models.UniqueConstraint(fields=["complaint"], condition=models.Q(is_active=True),
                                               name="one_active_assignment_per_complaint")]


class ComplaintUpdate(models.Model):
    """Timeline entry: submission, AI analysis, assignment, status change, comment, review."""

    class Kind(models.TextChoices):
        SUBMITTED = "SUBMITTED", "Submitted"
        AI = "AI", "AI analysis"
        ASSIGNED = "ASSIGNED", "Assignment"
        STATUS = "STATUS", "Status change"
        COMMENT = "COMMENT", "Work update"
        REVIEW = "REVIEW", "Admin review"

    complaint = models.ForeignKey(Complaint, on_delete=models.CASCADE, related_name="updates")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    kind = models.CharField(max_length=12, choices=Kind.choices)
    old_status = models.CharField(max_length=20, blank=True)
    new_status = models.CharField(max_length=20, blank=True)
    message = models.TextField(blank=True)
    visible_to_student = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.complaint.code} {self.kind}"

    @property
    def new_status_label(self):
        return Status(self.new_status).label if self.new_status else ""
