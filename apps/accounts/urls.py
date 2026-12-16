from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("register/", views.register, name="register"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("profile/", views.edit_profile, name="profile"),
    path("company/", views.edit_company, name="company"),
    path("resumes/<int:id>/", views.download_resume, name="resume"),
]
