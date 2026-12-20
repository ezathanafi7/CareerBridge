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
    # Forgot password (F02 extension)
    path("password-reset/", views.password_reset, name="password_reset"),
    path("password-reset/sent/", views.password_reset_sent, name="password_reset_sent"),
    path("reset/<uidb64>/<token>/", views.password_reset_confirm, name="password_reset_confirm"),
    path("reset/done/", views.password_reset_complete, name="password_reset_complete"),
    # Account security: sign-in methods and passwords
    path("security/", views.account_security, name="security"),
    path("security/confirm/", views.confirm_identity, name="confirm_identity"),
    path("security/unlink/<slug:provider>/", views.unlink_provider, name="unlink_provider"),
]
