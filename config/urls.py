"""Root URLs: each module keeps its own urls.py, mounted here under a clear prefix."""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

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

if settings.DEBUG:
    # On a laptop, Django serves company logos itself. Resumes are never served directly: they go through
    # accounts:resume, which checks who is asking (REQ_F017).
    urlpatterns += static(f"{settings.MEDIA_URL}logos/", document_root=settings.MEDIA_ROOT / "logos")
