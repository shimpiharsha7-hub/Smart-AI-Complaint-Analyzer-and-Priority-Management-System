import os

from django.core.management.base import BaseCommand

from accounts.models import User
from core.models import AllowedEmailDomain, SystemSetting


class Command(BaseCommand):
    help = ("Idempotent production setup: system settings, allowed email domains and the first Super Admin "
            "from environment variables (SUPERADMIN_USERNAME, SUPERADMIN_EMAIL, SUPERADMIN_PASSWORD, "
            "ALLOWED_EMAIL_DOMAINS, COLLEGE_NAME).")

    def handle(self, *args, **opts):
        s = SystemSetting.load()
        if os.environ.get("COLLEGE_NAME") and s.college_name == SystemSetting._meta.get_field("college_name").default:
            s.college_name = os.environ["COLLEGE_NAME"]
            s.save()
        for d in [x.strip().lower().lstrip("@") for x in os.environ.get("ALLOWED_EMAIL_DOMAINS", "").split(",") if x.strip()]:
            _, created = AllowedEmailDomain.objects.get_or_create(domain=d)
            if created:
                self.stdout.write(f"Allowed email domain added: @{d}")

        username = os.environ.get("SUPERADMIN_USERNAME")
        password = os.environ.get("SUPERADMIN_PASSWORD")
        email = os.environ.get("SUPERADMIN_EMAIL", f"{username}@example.com" if username else "")
        if User.objects.filter(role=User.Role.SUPERADMIN).exists():
            self.stdout.write("Super Admin already exists - nothing to create.")
        elif username and password:
            User.objects.create_superuser(username=username, email=email, password=password,
                                          full_name="System Administrator")
            self.stdout.write(self.style.SUCCESS(f"Super Admin '{username}' created."))
        else:
            self.stdout.write(self.style.WARNING(
                "No Super Admin exists. Set SUPERADMIN_USERNAME and SUPERADMIN_PASSWORD and run bootstrap again, "
                "or run: python manage.py createsuperuser"))
