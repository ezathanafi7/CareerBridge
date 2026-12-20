"""Root URLs: each module keeps its own urls.py, mounted here under a clear prefix."""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.shortcuts import redirect
from django.urls import include, path, re_path

urlpatterns = [
    path("django-admin/", admin.site.urls),               # Django's built-in data admin (developers only)
    path("", include("apps.core.urls")),                   # home page and /dashboard/
    path("accounts/", include("apps.accounts.urls")),      # Module 1
    path("jobs/", include("apps.jobs.urls")),              # Module 2
    path("applications/", include("apps.applications.urls")),  # Module 3
    path("career-fairs/", include("apps.career_fairs.urls")),   # Module 4
    path("ai/", include("apps.ai_tools.urls")),            # Module 5
    path("administration/", include("apps.administration.urls")),  # Module 6
]

if settings.SOCIAL_LOGIN_INSTALLED:
    from apps.accounts.views import account_inactive

    def own_page(name):
        """allauth's own email/password pages are not used: CareerBridge has its own, so send people there."""
        return lambda request, *args, **kwargs: redirect(name)

    urlpatterns += [
        path("auth/login/", own_page("accounts:login")),
        path("auth/signup/", own_page("accounts:register")),
        path("auth/logout/", own_page("accounts:login")),
        path("auth/inactive/", account_inactive),
        path("auth/3rdparty/", own_page("accounts:security")),
        re_path(r"^auth/(password|email|reauthenticate|confirm-email|login/code|phone)/", own_page("accounts:security")),
        # What remains: /auth/google/..., /auth/microsoft/..., and /auth/3rdparty/signup|login/cancelled|login/error/
        path("auth/", include("allauth.urls")),
    ]

if settings.DEBUG:
    # On a laptop, Django serves company logos itself. Resumes are never served directly: they go through
    # accounts:resume, which checks who is asking (REQ_F017).
    urlpatterns += static(f"{settings.MEDIA_URL}logos/", document_root=settings.MEDIA_ROOT / "logos")
