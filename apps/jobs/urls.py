from django.urls import path

from . import company_views, views

app_name = "jobs"

urlpatterns = [
    path("", views.job_list, name="list"),
    path("<int:id>/", views.job_detail, name="detail"),
    path("<int:id>/apply/", views.apply, name="apply"),
    path("<int:id>/save/", views.toggle_saved, name="toggle_saved"),
    path("saved/", views.saved_jobs, name="saved"),
    # Companies: browse employers and view a company profile
    path("companies/", company_views.company_list, name="companies"),
    path("companies/<int:id>/", company_views.company_detail, name="company"),
    # Employer: manage own postings
    path("my-postings/", views.my_postings, name="my_postings"),
    path("my-postings/new/", views.create_posting, name="create"),
    path("my-postings/<int:id>/edit/", views.edit_posting, name="edit"),
    path("my-postings/<int:id>/close/", views.close_posting, name="close"),
    path("my-postings/<int:id>/delete/", views.delete_posting, name="delete"),
]
