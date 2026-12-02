"""Sidebar navigation per role: (label, url name, icon, active-prefix)."""
from django.urls import reverse

NAV = {
    "STUDENT": [
        ("Overview", [
            ("Dashboard", "student:dashboard", "home"),
            ("Submit complaint", "student:submit", "plus-circle"),
            ("My complaints", "student:list", "list"),
        ]),
    ],
    "STAFF": [
        ("Work", [
            ("Dashboard", "staff:dashboard", "home"),
            ("Assigned complaints", "staff:list", "inbox"),
            ("My work history", "staff:history", "clock"),
        ]),
    ],
    "ADMIN": [
        ("Overview", [
            ("Dashboard", "admin:dashboard", "home"),
            ("Complaints", "admin:list", "inbox"),
            ("Monitoring", "admin:monitoring", "activity"),
        ]),
        ("Insights", [
            ("Reports & analytics", "admin:reports", "bar-chart"),
            ("AI analyzer", "admin:ai", "cpu"),
        ]),
    ],
    "SUPERADMIN": [
        ("Overview", [
            ("Dashboard", "superadmin:dashboard", "home"),
        ]),
        ("People", [
            ("HODs", "superadmin:admins", "shield"),
            ("Staff", "superadmin:staff", "briefcase"),
            ("Students", "superadmin:students", "users"),
        ]),
        ("System", [
            ("Departments", "superadmin:departments", "layers"),
            ("Settings & domains", "superadmin:settings", "settings"),
            ("AI model", "superadmin:ai", "cpu"),
            ("Audit logs", "superadmin:audit", "file-text"),
        ]),
    ],
}

PORTAL_NAMES = {"STUDENT": "Student Portal", "STAFF": "Staff Portal", "ADMIN": "HOD Portal",
                "SUPERADMIN": "Super Admin Console"}


def nav_for(user, path):
    groups = []
    for title, items in NAV.get(user.role, []):
        built = []
        for label, name, icon in items:
            url = reverse(name)
            # dashboard links are exact; others match their sub-pages too
            active = path == url if name.endswith("dashboard") else path.startswith(url)
            built.append({"label": label, "url": url, "icon": icon, "active": active})
        groups.append({"title": title, "items": built})
    return groups
