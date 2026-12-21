"""Values every page can use: sign-in options, the support contact and (Admin only) new support messages."""
from django.conf import settings

from apps.accounts.security import provider_options


def site(request):
    options = provider_options()
    context = {
        "social_providers": [p for p in options if p["available"]],
        "social_options": options,
        "social_unavailable": " or ".join(p["name"] for p in options if not p["available"]),
        # On a developer's computer (DEBUG) the unavailable buttons explain how to turn them on; on the live site they
        # only say that the option isn't available.
        "social_setup_hint": settings.DEBUG,
        "social_installed": settings.SOCIAL_LOGIN_INSTALLED,
        "support_email": settings.SUPPORT_EMAIL,
    }
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated and user.is_portal_admin:
        from .models import SupportRequest

        context["support_new_count"] = SupportRequest.objects.filter(status=SupportRequest.Status.NEW).count()
    return context
