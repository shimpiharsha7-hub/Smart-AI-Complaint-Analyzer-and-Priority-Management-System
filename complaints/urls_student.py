from django.urls import path

from . import views_student as v

app_name = "student"

urlpatterns = [
    path("", v.dashboard, name="dashboard"),
    path("complaints/", v.complaint_list, name="list"),
    path("complaints/new/", v.submit, name="submit"),
    path("complaints/<str:code>/", v.detail, name="detail"),
]
