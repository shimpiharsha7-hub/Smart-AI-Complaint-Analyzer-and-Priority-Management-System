import io
import zipfile

from django import forms
from django.conf import settings

from accounts.models import User
from core.forms import StyledFormMixin
from core.models import Department

from .models import CATEGORY_CHOICES, STAFF_TRANSITIONS, Priority, Status

ALLOWED_TYPES = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp",
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def validate_upload(f):
    """Checks extension, size AND the real file content (magic bytes / image decode)."""
    name = f.name.lower()
    ext = "." + name.rsplit(".", 1)[-1] if "." in name else ""
    if ext not in ALLOWED_TYPES:
        raise forms.ValidationError("Allowed file types: JPG, PNG, WEBP, PDF, DOCX.")
    if f.size > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise forms.ValidationError(f"File is too large (maximum {settings.MAX_UPLOAD_MB} MB).")
    data = f.read()
    f.seek(0)
    ctype = ALLOWED_TYPES[ext]
    if ctype.startswith("image/"):
        try:
            from PIL import Image
            img = Image.open(io.BytesIO(data))
            img.verify()
            fmt = (img.format or "").lower()
        except Exception:
            raise forms.ValidationError("The image file is damaged or not a real image.")
        if {"jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}.get(fmt) != ctype:
            raise forms.ValidationError("The file content does not match its extension.")
    elif ext == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise forms.ValidationError("This is not a valid PDF file.")
    elif ext == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if "word/document.xml" not in z.namelist():
                    raise ValueError
        except Exception:
            raise forms.ValidationError("This is not a valid DOCX document.")
    f.validated_content_type = ctype
    return f


class ComplaintForm(StyledFormMixin, forms.Form):
    title = forms.CharField(max_length=150, min_length=8,
                            widget=forms.TextInput(attrs={"placeholder": "e.g. Projector not working in Room 204"}))
    department = forms.ModelChoiceField(queryset=Department.objects.none(), empty_label="Select department")
    description = forms.CharField(min_length=20, max_length=4000, widget=forms.Textarea(attrs={
        "rows": 7, "placeholder": "Describe the problem: what happened, where, since when, and who is affected."}))
    attachment = forms.FileField(required=False, help_text="Optional · JPG, PNG, WEBP, PDF or DOCX · max 5 MB")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["department"].queryset = Department.objects.filter(is_active=True)
        self.fields["attachment"].widget.attrs["accept"] = ",".join(ALLOWED_TYPES)

    def clean_attachment(self):
        f = self.cleaned_data.get("attachment")
        return validate_upload(f) if f else None

    def clean_title(self):
        return " ".join(self.cleaned_data["title"].split())


class FilterForm(StyledFormMixin, forms.Form):
    q = forms.CharField(required=False, widget=forms.TextInput(attrs={"placeholder": "Search ID or title"}))
    status = forms.ChoiceField(required=False, choices=[("", "All statuses")] + Status.choices)
    priority = forms.ChoiceField(required=False, choices=[("", "All priorities")] + Priority.choices)
    category = forms.ChoiceField(required=False, choices=[("", "All categories")] + CATEGORY_CHOICES)
    department = forms.ModelChoiceField(required=False, queryset=Department.objects.none(),
                                        empty_label="All departments")
    date_from = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    date_to = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))

    def __init__(self, *args, departments=None, **kwargs):
        super().__init__(*args, **kwargs)
        if departments is None:
            del self.fields["department"]
        else:
            self.fields["department"].queryset = departments
        for f in self.fields.values():
            f.widget.attrs.pop("required", None)

    def apply(self, qs):
        if not self.is_valid():
            return qs
        d = self.cleaned_data
        if d.get("q"):
            from django.db.models import Q
            qs = qs.filter(Q(code__icontains=d["q"].strip()) | Q(title__icontains=d["q"].strip()))
        for key in ("status", "priority", "category"):
            if d.get(key):
                qs = qs.filter(**{key: d[key]})
        if d.get("department"):
            qs = qs.filter(department=d["department"])
        if d.get("date_from"):
            qs = qs.filter(created_at__date__gte=d["date_from"])
        if d.get("date_to"):
            qs = qs.filter(created_at__date__lte=d["date_to"])
        return qs


class StaffUpdateForm(StyledFormMixin, forms.Form):
    status = forms.ChoiceField(required=False, label="Change status")
    message = forms.CharField(required=False, label="Work update / remarks", widget=forms.Textarea(attrs={
        "rows": 4, "placeholder": "What was done? For Resolved/Rejected, explain the outcome."}))

    def __init__(self, *args, complaint=None, **kwargs):
        super().__init__(*args, **kwargs)
        allowed = STAFF_TRANSITIONS.get(complaint.status, []) if complaint else []
        self.fields["status"].choices = [("", "Keep current status (add update only)")] + [
            (s.value, s.label) for s in allowed]
        self.fields["status"].widget.attrs.pop("required", None)
        self.fields["message"].widget.attrs.pop("required", None)


class AssignForm(StyledFormMixin, forms.Form):
    staff = forms.ModelChoiceField(queryset=User.objects.none(), empty_label="Select staff member")
    note = forms.CharField(required=False, max_length=300,
                           widget=forms.TextInput(attrs={"placeholder": "Instructions for staff (optional)"}))

    def __init__(self, *args, complaint=None, **kwargs):
        super().__init__(*args, **kwargs)
        qs = User.objects.filter(role=User.Role.STAFF, is_active=True,
                                 staff_profile__department=complaint.department).select_related("staff_profile")
        self.fields["staff"].queryset = qs
        self.fields["staff"].label_from_instance = lambda u: (
            f"{u.display_name} · {u.staff_profile.designation or 'Staff'} · "
            f"{u.assigned_complaints.filter(status__in=['ASSIGNED', 'IN_PROGRESS']).count()} open")


class ReviewForm(StyledFormMixin, forms.Form):
    category = forms.ChoiceField(choices=CATEGORY_CHOICES, label="Final category")
    priority = forms.ChoiceField(choices=Priority.choices, label="Final priority")
    reason = forms.CharField(required=False, max_length=300, label="Reason (recommended when correcting)",
                             widget=forms.TextInput(attrs={"placeholder": "Why is the AI prediction changed?"}))


class ReopenForm(StyledFormMixin, forms.Form):
    reason = forms.CharField(min_length=10, max_length=300, widget=forms.TextInput(
        attrs={"placeholder": "Why is this complaint being reopened?"}))


class AnalyzerForm(StyledFormMixin, forms.Form):
    title = forms.CharField(max_length=150, required=False)
    description = forms.CharField(min_length=10, max_length=4000, widget=forms.Textarea(attrs={"rows": 5}))
