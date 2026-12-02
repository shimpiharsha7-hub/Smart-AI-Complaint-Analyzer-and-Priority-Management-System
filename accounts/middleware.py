from django.contrib import messages
from django.contrib.auth import logout
from django.shortcuts import redirect
from django.urls import reverse


class ActiveAccountMiddleware:
    """Logs out a session immediately if its account was deactivated meanwhile."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and not user.is_active:
            logout(request)
            messages.error(request, "Your account has been deactivated. Contact the administrator.")
            return redirect("login")
        return self.get_response(request)


class ForcePasswordChangeMiddleware:
    """Accounts created or reset by the Super Admin must set their own password first."""

    ALLOWED = ("accounts:password_change", "accounts:logout")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and user.must_change_password:
            allowed = {reverse(n) for n in self.ALLOWED}
            if request.path not in allowed and not request.path.startswith("/static/"):
                messages.info(request, "Please set a new password before continuing.")
                return redirect("accounts:password_change")
        return self.get_response(request)
