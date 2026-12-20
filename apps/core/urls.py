from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.home, name="home"),
    path("dashboard/", views.dashboard, name="dashboard"),
    # Help, support and policy pages (footer)
    path("about/", views.about, name="about"),
    path("help/", views.help_centre, name="help"),
    path("contact/", views.contact, name="contact"),
    path("contact/sent/", views.contact_sent, name="contact_sent"),
    path("report-a-concern/", views.contact, {"concern": True}, name="report"),
    path("accessibility/", views.accessibility, name="accessibility"),
    path("privacy/", views.privacy, name="privacy"),
    path("terms/", views.terms, name="terms"),
    path("cookies/", views.cookies, name="cookies"),
    path("ai-and-resume-processing/", views.ai_processing, name="ai_processing"),
    path("for-employers/", views.for_employers, name="for_employers"),
]
