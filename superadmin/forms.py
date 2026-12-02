from django import forms

from accounts.forms import validate_username
from accounts.models import AdminProfile, StaffProfile, User, phone_validator
from core.forms import StyledFormMixin
from core.models import AllowedEmailDomain, Department, SystemSetting


class DepartmentForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Department
        fields = ["code", "name", "description", "is_active"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def clean_code(self):
        code = self.cleaned_data["code"].strip().upper()
        if Department.objects.filter(code__iexact=code).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("A department with this code already exists.")
        return code

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if Department.objects.filter(name__iexact=name).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("A department with this name already exists.")
        return name


class AccountForm(StyledFormMixin, forms.Form):
    """Shared fields for staff and admin accounts created by the Super Admin."""
    full_name = forms.CharField(max_length=150, min_length=3)
    username = forms.CharField(max_length=30)
    email = forms.EmailField()
    phone = forms.CharField(max_length=16, required=False, validators=[phone_validator])
    employee_id = forms.CharField(max_length=30, label="Employee ID")
    designation = forms.CharField(max_length=100, required=False)
    is_active = forms.BooleanField(required=False, initial=True, label="Account active")

    profile_model = None

    def __init__(self, *args, instance=None, **kwargs):
        self.instance = instance
        super().__init__(*args, **kwargs)
        if instance is not None:
            self.fields["username"].disabled = True
            self.fields["username"].help_text = "Usernames cannot be changed."

    def clean_username(self):
        if self.instance is not None:
            return self.instance.username
        value = self.cleaned_data["username"].strip()
        validate_username(value)
        return value

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        qs = User.objects.filter(email__iexact=email)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("Another account already uses this email.")
        return email

    def clean_employee_id(self):
        value = self.cleaned_data["employee_id"].strip().upper()
        qs = self.profile_model.objects.filter(employee_id__iexact=value)
        if self.instance is not None:
            qs = qs.exclude(user=self.instance)
        if qs.exists():
            raise forms.ValidationError("This employee ID is already registered.")
        return value


class StaffAccountForm(AccountForm):
    department = forms.ModelChoiceField(queryset=Department.objects.none(), empty_label="Select department")
    profile_model = StaffProfile

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["department"].queryset = Department.objects.filter(is_active=True) if self.instance is None \
            else Department.objects.all()


class AdminAccountForm(AccountForm):
    departments = forms.ModelMultipleChoiceField(queryset=Department.objects.none(),
                                                 widget=forms.CheckboxSelectMultiple,
                                                 help_text="The admin will only see complaints of these departments.")
    profile_model = AdminProfile

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["departments"].queryset = Department.objects.all()


class SettingsForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = SystemSetting
        fields = ["college_name", "college_short_name", "address", "support_email", "support_phone",
                  "sla_high_hours", "sla_medium_hours", "sla_low_hours", "allow_student_registration"]
        labels = {"sla_high_hours": "SLA for HIGH priority (hours)", "sla_medium_hours": "SLA for MEDIUM (hours)",
                  "sla_low_hours": "SLA for LOW (hours)"}

    def clean(self):
        d = super().clean()
        h, m, lo = d.get("sla_high_hours"), d.get("sla_medium_hours"), d.get("sla_low_hours")
        if h and m and lo and not (0 < h <= m <= lo):
            raise forms.ValidationError("SLA hours must satisfy HIGH ≤ MEDIUM ≤ LOW and be greater than zero.")
        return d


class DomainForm(StyledFormMixin, forms.Form):
    domain = forms.CharField(max_length=120, widget=forms.TextInput(attrs={"placeholder": "college.edu.in"}))

    def clean_domain(self):
        import re
        d = self.cleaned_data["domain"].strip().lower().lstrip("@")
        if not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", d):
            raise forms.ValidationError("Enter a valid domain such as college.edu.in")
        if AllowedEmailDomain.objects.filter(domain=d).exists():
            raise forms.ValidationError("This domain is already in the list.")
        return d
