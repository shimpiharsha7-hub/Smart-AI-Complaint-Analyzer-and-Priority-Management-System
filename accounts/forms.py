from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import PasswordChangeForm

from core.forms import StyledFormMixin
from core.models import AllowedEmailDomain, Department

from .models import StudentProfile, User, phone_validator

USERNAME_HELP = "4-30 characters: letters, numbers and . _ - only."


def validate_username(value):
    import re
    if not re.fullmatch(r"[A-Za-z0-9._-]{4,30}", value):
        raise forms.ValidationError(USERNAME_HELP)
    if User.objects.filter(username__iexact=value).exists():
        raise forms.ValidationError("This username is already taken.")


class LoginForm(StyledFormMixin, forms.Form):
    username = forms.CharField(max_length=150, widget=forms.TextInput(attrs={"autocomplete": "username",
                                                                             "placeholder": "Username or email"}))
    password = forms.CharField(widget=forms.PasswordInput(attrs={"autocomplete": "current-password",
                                                                  "placeholder": "Password"}))


class StudentRegistrationForm(StyledFormMixin, forms.Form):
    full_name = forms.CharField(max_length=150, min_length=3)
    username = forms.CharField(max_length=30, help_text=USERNAME_HELP)
    email = forms.EmailField(label="College email")
    phone = forms.CharField(max_length=16, validators=[phone_validator])
    enrollment_no = forms.CharField(max_length=30, required=False, label="Enrollment number (optional)")
    department = forms.ModelChoiceField(queryset=Department.objects.none(), required=False,
                                        label="Department (optional)")
    password1 = forms.CharField(label="Password", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
                                help_text="At least 8 characters, not entirely numeric, not too common.")
    password2 = forms.CharField(label="Confirm password", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["department"].queryset = Department.objects.filter(is_active=True)
        domains = list(AllowedEmailDomain.objects.filter(is_active=True).values_list("domain", flat=True))
        self.allowed_domains = domains
        if domains:
            self.fields["email"].help_text = "Allowed domains: " + ", ".join("@" + d for d in domains)

    def clean_username(self):
        value = self.cleaned_data["username"].strip()
        validate_username(value)
        return value

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        domain = email.rsplit("@", 1)[-1]
        if not self.allowed_domains:
            raise forms.ValidationError("Student registration is not open yet: no college email domain is configured.")
        if domain not in self.allowed_domains:
            raise forms.ValidationError("Please use your official college email address (" +
                                        ", ".join("@" + d for d in self.allowed_domains) + ").")
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean_enrollment_no(self):
        value = (self.cleaned_data.get("enrollment_no") or "").strip().upper()
        if value and StudentProfile.objects.filter(enrollment_no__iexact=value).exists():
            raise forms.ValidationError("This enrollment number is already registered.")
        return value or None

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "The two passwords do not match.")
        if p1:
            probe = User(username=data.get("username", ""), email=data.get("email", ""),
                         full_name=data.get("full_name", ""))
            try:
                password_validation.validate_password(p1, probe)
            except forms.ValidationError as e:
                self.add_error("password1", e)
        return data


class ProfileForm(StyledFormMixin, forms.ModelForm):
    """Only name and phone are editable; username, email and role are protected."""

    class Meta:
        model = User
        fields = ["full_name", "phone"]


class StudentExtraForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = StudentProfile
        fields = ["year_of_study", "department"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["department"].queryset = Department.objects.filter(is_active=True)


class StyledPasswordChangeForm(StyledFormMixin, PasswordChangeForm):
    pass
