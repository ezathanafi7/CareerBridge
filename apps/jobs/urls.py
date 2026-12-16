from django.urls import path

from . import views

app_name = "jobs"

urlpatterns = [
    path("", views.job_list, name="list"),
    path("<int:id>/", views.job_detail, name="detail"),
    path("<int:id>/apply/", views.apply, name="apply"),
    # Employer: manage own postings
    path("my-postings/", views.my_postings, name="my_postings"),
    path("my-postings/new/", views.create_posting, name="create"),
    path("my-postings/<int:id>/edit/", views.edit_posting, name="edit"),
    path("my-postings/<int:id>/close/", views.close_posting, name="close"),
    path("my-postings/<int:id>/delete/", views.delete_posting, name="delete"),
]
