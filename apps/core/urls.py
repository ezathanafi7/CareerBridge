from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.home, name="home"),
    path("dashboard/", views.dashboard, name="dashboard"),
    # F24 Report a Concern
    path("report-a-concern/", views.report_concern, name="report"),
    path("report-a-concern/sent/", views.report_sent, name="report_sent"),
]
