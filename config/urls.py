from django.urls import include, path

from accounts import views as account_views

urlpatterns = [
    path("", include("core.urls")),
    path("accounts/", include("accounts.urls")),
    path("login/", account_views.login_view, name="login"),
    path("student/", include("complaints.urls_student")),
    path("staff/", include("complaints.urls_staff")),
    path("manage/", include("complaints.urls_admin")),
    path("system/", include("superadmin.urls")),
]

handler403 = "core.views.error_403"
handler404 = "core.views.error_404"
handler500 = "core.views.error_500"
