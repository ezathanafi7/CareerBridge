"""Values every page can use: sign-in options, the support contact and (Admin only) new support messages."""
from django.conf import settings

from apps.accounts.security import configured_providers


def site(request):
    context = {
        "social_providers": configured_providers(),
        "social_installed": settings.SOCIAL_LOGIN_INSTALLED,
        "support_email": settings.SUPPORT_EMAIL,
    }
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated and user.is_portal_admin:
        from .models import SupportRequest

        context["support_new_count"] = SupportRequest.objects.filter(status=SupportRequest.Status.NEW).count()
    return context
