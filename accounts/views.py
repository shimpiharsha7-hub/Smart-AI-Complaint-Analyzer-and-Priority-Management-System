from django.conf import settings
from django.contrib import messages
from django.contrib.auth.hashers import make_password
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from core.models import SystemSetting
from core.services import audit, client_ip

from . import otp
from .forms import LoginForm, ProfileForm, StudentExtraForm, StudentRegistrationForm, StyledPasswordChangeForm
from .models import StudentProfile, User

PORTALS = {
    "student": ("STUDENT", "Student Login", "Submit and track your complaints."),
    "staff": ("STAFF", "Staff Login", "Manage complaints assigned to you."),
    "admin": ("ADMIN", "HOD Login", "Review, assign and monitor departmental complaints."),
    "superadmin": ("SUPERADMIN", "Super Admin Login", "System-level administration."),
}
HOME = {"STUDENT": "student:dashboard", "STAFF": "staff:dashboard", "ADMIN": "admin:dashboard",
        "SUPERADMIN": "superadmin:dashboard"}


def home_url_for(user):
    return reverse(HOME.get(user.role, "core:landing"))


def _lock_key(request, username):
    return f"login-fail:{(username or '').lower()}:{client_ip(request)}"


def _complete_login(request, user, nxt=""):
    login(request, user)
    audit(request, "LOGIN", f"{user.username} signed in", target=user)
    if nxt and url_has_allowed_host_and_scheme(nxt, {request.get_host()}, request.is_secure()):
        return redirect(nxt)
    return redirect(home_url_for(user))


def login_view(request):
    portal = request.GET.get("portal") or request.POST.get("portal") or "student"
    if portal not in PORTALS:
        portal = "student"
    role, title, subtitle = PORTALS[portal]
    if request.user.is_authenticated:
        return redirect(home_url_for(request.user))

    form = LoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        ident = form.cleaned_data["username"].strip()
        key = _lock_key(request, ident)
        fails = cache.get(key, 0)
        if fails >= settings.LOGIN_MAX_ATTEMPTS:
            messages.error(request, "Too many failed attempts. Please wait 15 minutes and try again.")
        else:
            username = ident
            if "@" in ident:
                match = User.objects.filter(email__iexact=ident).first()
                username = match.username if match else ident
            user = authenticate(request, username=username, password=form.cleaned_data["password"])
            if user is None:
                cache.set(key, fails + 1, settings.LOGIN_LOCKOUT_SECONDS)
                inactive = User.objects.filter(username__iexact=username, is_active=False).exists()
                messages.error(request, "This account is deactivated. Contact the administrator." if inactive
                               else "Invalid username or password.")
                audit(request, "LOGIN_FAILED", f"Failed login for '{ident[:60]}' on {portal} portal",
                      details={"portal": portal})
            elif user.role != role:
                messages.error(request, f"This is not a {User.Role(role).label} account. "
                                        f"Please use the {User.Role(user.role).label} login.")
            else:
                cache.delete(key)
                nxt = request.GET.get("next") or request.POST.get("next") or ""
                if otp.required_for(user):
                    # Password is correct; finish the login only after the emailed code is entered.
                    if otp.issue(request, user, portal, nxt):
                        audit(request, "OTP_SENT", f"Login code emailed to {user.username}", target=user, actor=user)
                        return redirect("accounts:verify_otp")
                    messages.error(request, "We could not send the verification code to your email right now. "
                                            "Please try again in a few minutes or contact the administrator.")
                else:
                    return _complete_login(request, user, nxt)
    return render(request, "accounts/login.html", {
        "form": form, "portal": portal, "portal_title": title, "portal_subtitle": subtitle,
        "portals": PORTALS, "next": request.GET.get("next", ""),
    })


def verify_otp_view(request):
    if request.user.is_authenticated:
        return redirect(home_url_for(request.user))
    data = otp.pending(request)
    if not data:
        messages.info(request, "Please sign in first.")
        return redirect("login")
    user = User.objects.filter(pk=data["uid"], is_active=True).first()
    portal = data.get("portal", "student")
    login_url = f"{reverse('login')}?portal={portal}"
    if user is None:
        otp.clear(request)
        messages.error(request, "This account is no longer available.")
        return redirect(login_url)

    if request.method == "POST":
        action = request.POST.get("action", "verify")
        if action == "cancel":
            otp.clear(request)
            return redirect(login_url)
        if action == "resend":
            wait = otp.seconds_until_resend(request)
            if wait:
                messages.warning(request, f"Please wait {wait} seconds before requesting a new code.")
            elif otp.issue(request, user, portal, data.get("next", "")):
                audit(request, "OTP_SENT", f"Login code re-sent to {user.username}", target=user, actor=user)
                messages.success(request, "A new code has been sent to your email.")
            else:
                messages.error(request, "We could not send a new code right now. Please try again shortly.")
            return redirect("accounts:verify_otp")

        result = otp.check(otp.login_ident(user.pk), request.POST.get("code", ""))
        if result == "ok":
            request.session.pop(otp.SESSION_KEY, None)
            user.backend = data.get("backend") or "django.contrib.auth.backends.ModelBackend"
            return _complete_login(request, user, data.get("next", ""))
        audit(request, "OTP_FAILED", f"Wrong or expired login code for {user.username} ({result})",
              target=user, actor=user)
        if result == "wrong":
            left = otp.attempts_left(otp.login_ident(user.pk))
            messages.error(request, f"Incorrect code. {left} attempt{'s' if left != 1 else ''} left.")
            return redirect("accounts:verify_otp")
        otp.clear(request)
        messages.error(request, "Too many incorrect codes. Please sign in again." if result == "locked"
                       else "Your code has expired. Please sign in again to get a new one.")
        return redirect(login_url)

    return render(request, "accounts/verify_otp.html", {
        "masked_email": otp.mask_email(user.email), "portal": portal, "mode": "login",
        "ttl_minutes": max(otp.ttl() // 60, 1), "resend_wait": otp.seconds_until_resend(request),
        "attempts_left": otp.attempts_left(otp.login_ident(user.pk)),
    })


def register_view(request):
    if request.user.is_authenticated:
        return redirect(home_url_for(request.user))
    system = SystemSetting.load()
    if not system.allow_student_registration:
        return render(request, "accounts/register_closed.html")
    form = StudentRegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        data = {"username": d["username"], "email": d["email"], "password_hash": make_password(d["password1"]),
                "full_name": d["full_name"], "phone": d["phone"], "enrollment_no": d.get("enrollment_no") or None,
                "department_id": d["department"].pk if d.get("department") else None}
        if otp.registration_required():
            # Prove the college email is real before the account exists.
            if otp.issue_registration(request, data):
                return redirect("accounts:register_verify")
            messages.error(request, "We could not send the verification code to that email right now. "
                                    "Please check the address or try again in a few minutes.")
        else:
            user = _create_student(data)
            audit(request, "STUDENT_REGISTERED", f"Student account {user.username} registered", target=user,
                  actor=user)
            messages.success(request, "Registration successful. Please sign in with your new account.")
            return redirect(f"{reverse('login')}?portal=student")
    return render(request, "accounts/register.html", {"form": form})


def _create_student(data):
    with transaction.atomic():
        user = User.objects.create_user(username=data["username"], email=data["email"], password=None,
                                        full_name=data["full_name"], phone=data["phone"], role=User.Role.STUDENT)
        user.password = data["password_hash"]
        user.save(update_fields=["password"])
        StudentProfile.objects.create(user=user, enrollment_no=data.get("enrollment_no"),
                                      department_id=data.get("department_id"))
    return user


def register_verify_view(request):
    if request.user.is_authenticated:
        return redirect(home_url_for(request.user))
    entry = otp.registration_pending(request)
    if not entry:
        messages.info(request, "Please fill in the registration form first.")
        return redirect("accounts:register")
    data = entry["data"]
    ident = otp.reg_ident(data["email"])

    if request.method == "POST":
        action = request.POST.get("action", "verify")
        if action == "cancel":
            otp.clear_registration(request)
            return redirect("accounts:register")
        if action == "resend":
            wait = otp.registration_seconds_until_resend(request)
            if wait:
                messages.warning(request, f"Please wait {wait} seconds before requesting a new code.")
            elif otp.issue_registration(request, data):
                messages.success(request, "A new code has been sent to your email.")
            else:
                messages.error(request, "We could not send a new code right now. Please try again shortly.")
            return redirect("accounts:register_verify")

        result = otp.check(ident, request.POST.get("code", ""))
        if result == "ok":
            otp.clear_registration(request)
            # Someone may have taken the username / email / enrollment no. while the code was pending.
            taken = (User.objects.filter(username__iexact=data["username"]).exists()
                     or User.objects.filter(email__iexact=data["email"]).exists()
                     or (data.get("enrollment_no") and
                         StudentProfile.objects.filter(enrollment_no__iexact=data["enrollment_no"]).exists()))
            if taken:
                messages.error(request, "That username, email or enrollment number was registered in the meantime. "
                                        "Please register again with different details.")
                return redirect("accounts:register")
            user = _create_student(data)
            audit(request, "STUDENT_REGISTERED", f"Student account {user.username} registered (email verified)",
                  target=user, actor=user)
            messages.success(request, "Email verified and account created. Please sign in.")
            return redirect(f"{reverse('login')}?portal=student")
        if result == "wrong":
            left = otp.attempts_left(ident)
            messages.error(request, f"Incorrect code. {left} attempt{'s' if left != 1 else ''} left.")
            return redirect("accounts:register_verify")
        otp.clear_registration(request)
        messages.error(request, "Too many incorrect codes. Please register again." if result == "locked"
                       else "Your code has expired. Please register again to get a new one.")
        return redirect("accounts:register")

    return render(request, "accounts/verify_otp.html", {
        "masked_email": otp.mask_email(data["email"]), "portal": "student", "mode": "register",
        "ttl_minutes": max(otp.ttl() // 60, 1), "resend_wait": otp.registration_seconds_until_resend(request),
        "attempts_left": otp.attempts_left(ident),
    })


@require_POST
def logout_view(request):
    if request.user.is_authenticated:
        audit(request, "LOGOUT", f"{request.user.username} signed out", target=request.user)
    logout(request)
    messages.success(request, "You have been signed out securely.")
    return redirect("core:landing")


@login_required
def profile_view(request):
    user = request.user
    form = ProfileForm(request.POST or None, instance=user, prefix="p")
    extra = None
    if user.is_student:
        profile, _ = StudentProfile.objects.get_or_create(user=user)
        extra = StudentExtraForm(request.POST or None, instance=profile, prefix="s")
    if request.method == "POST":
        if form.is_valid() and (extra is None or extra.is_valid()):
            # username, email and role are not part of the forms, so they cannot be changed here
            form.save()
            if extra:
                extra.save()
            audit(request, "PROFILE_UPDATED", f"{user.username} updated their profile", target=user)
            messages.success(request, "Profile updated.")
            return redirect("accounts:profile")
    return render(request, "accounts/profile.html", {"form": form, "extra": extra})


@login_required
def password_change_view(request):
    form = StyledPasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        if user.must_change_password:
            user.must_change_password = False
            user.save(update_fields=["must_change_password"])
        update_session_auth_hash(request, user)
        audit(request, "PASSWORD_CHANGED", f"{user.username} changed their password", target=user)
        messages.success(request, "Your password has been changed.")
        return redirect(home_url_for(user))
    return render(request, "accounts/password_change.html", {"form": form})
