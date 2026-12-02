from django.urls import path

from . import views_staff as v

app_name = "staff"

urlpatterns = [
    path("", v.dashboard, name="dashboard"),
    path("complaints/", v.complaint_list, name="list"),
    path("complaints/<str:code>/", v.detail, name="detail"),
    path("history/", v.history, name="history"),
]
