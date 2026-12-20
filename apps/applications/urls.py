from django.urls import path

from . import views

app_name = "applications"

urlpatterns = [
    # Job seeker
    path("", views.my_applications, name="my_applications"),
    path("<int:id>/history/", views.application_history, name="history"),
    # Employer
    path("received/", views.received_applications, name="received"),
    path("vacancy/<int:job_id>/", views.job_applicants, name="job_applicants"),
    path("<int:id>/review/", views.applicant_detail, name="applicant_detail"),
    path("<int:id>/status/", views.update_status, name="update_status"),
]
