from django.urls import path

from . import views

app_name = "administration"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("users/", views.user_list, name="users"),
    path("users/<int:id>/", views.user_detail, name="user_detail"),
    path("users/<int:id>/deactivate/", views.set_active, {"active": False}, name="deactivate_user"),
    path("users/<int:id>/reactivate/", views.set_active, {"active": True}, name="reactivate_user"),
    path("users/<int:id>/delete/", views.delete_user, name="delete_user"),
    path("postings/", views.posting_list, name="postings"),
    path("postings/<int:id>/", views.posting_detail, name="posting_detail"),
    path("postings/<int:id>/restore/", views.restore_posting_view, name="restore_posting"),
    path("applications/", views.application_list, name="applications"),
    path("ai-settings/", views.ai_settings, name="ai_settings"),
    path("concerns/", views.concern_list, name="concerns"),
    path("concerns/<int:id>/", views.concern_detail, name="concern_detail"),
]
