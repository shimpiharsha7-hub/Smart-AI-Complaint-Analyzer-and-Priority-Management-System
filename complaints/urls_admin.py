from django.urls import path

from . import views_admin as v

app_name = "admin"

urlpatterns = [
    path("", v.dashboard, name="dashboard"),
    path("complaints/", v.complaint_list, name="list"),
    path("complaints/<str:code>/", v.detail, name="detail"),
    path("monitoring/", v.monitoring, name="monitoring"),
    path("reports/", v.report_view, name="reports"),
    path("ai/", v.ai_view, name="ai"),
]
