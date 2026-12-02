from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def role_required(*roles):
    """Allows the view only for logged-in, active users whose role is in `roles`.
    Enforced on the server for every request, independent of what the UI shows."""

    def decorator(view):
        @login_required
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if request.user.role not in roles:
                raise PermissionDenied("Your account does not have access to this area.")
            return view(request, *args, **kwargs)

        return wrapped

    return decorator


student_required = role_required("STUDENT")
staff_required = role_required("STAFF")
admin_required = role_required("ADMIN")
superadmin_required = role_required("SUPERADMIN")
