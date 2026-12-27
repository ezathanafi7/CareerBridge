"""Values every page can use: sign-in options and (Admin only) the number of new concerns."""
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
    }
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated and user.is_portal_admin:
        from .models import ConcernReport

        context["concern_new_count"] = ConcernReport.objects.filter(status=ConcernReport.Status.NEW).count()
    return context
