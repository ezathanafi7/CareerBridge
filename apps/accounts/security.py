"""Account security helpers: 'recently signed in' checks and the list of sign-in methods.

A sensitive change (adding a password, linking or unlinking Google or Microsoft) is only allowed within
RECENT_AUTH_SECONDS of signing in or confirming the password, so someone using a computer that was left
signed in can't take over the account.
"""
import time
from functools import wraps

from django.conf import settings
from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver
from django.shortcuts import redirect
from django.urls import NoReverseMatch, reverse
from django.utils.http import urlencode

AUTH_TIME_KEY = "auth_time"

PROVIDERS = [  # shown in this order on the sign-in pages and Account security
    # show_when_off: show a greyed-out button while the keys are missing. CareerBridge uses Google; Microsoft stays
    # supported in the code but its button only appears once MICROSOFT_CLIENT_ID and its secret are in .env.
    {"id": "google", "name": "Google", "setting": "GOOGLE_CLIENT_ID", "show_when_off": True},
    {"id": "microsoft", "name": "Microsoft", "setting": "MICROSOFT_CLIENT_ID", "show_when_off": False},
]


@receiver(user_logged_in)
def remember_sign_in_time(sender, request, user, **kwargs):
    if request is not None and hasattr(request, "session"):
        request.session[AUTH_TIME_KEY] = int(time.time())


def mark_recently_authenticated(request):
    request.session[AUTH_TIME_KEY] = int(time.time())


def is_recently_authenticated(request):
    signed_in_at = request.session.get(AUTH_TIME_KEY, 0)
    return time.time() - signed_in_at <= settings.RECENT_AUTH_SECONDS


def recent_auth_required(view_func):
    """Send the person to 'Confirm it's you' first when their sign-in is older than RECENT_AUTH_SECONDS."""

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not is_recently_authenticated(request):
            return redirect(f"{reverse('accounts:confirm_identity')}?{urlencode({'next': reverse('accounts:security')})}")
        return view_func(request, *args, **kwargs)

    return wrapper


def configured_providers():
    """Google and Microsoft, but only the ones that are installed and have keys in .env."""
    if not settings.SOCIAL_LOGIN_INSTALLED:
        return []
    available = []
    for provider in PROVIDERS:
        if not getattr(settings, provider["setting"], ""):
            continue
        try:
            login_url = reverse(f"{provider['id']}_login")
        except NoReverseMatch:
            continue
        available.append({**provider, "login_url": login_url})
    return available


def provider_options():
    """The providers for the sign-in buttons, each marked available (installed and keyed) or not, so a missing key
    shows a greyed-out button instead of nothing. Providers with show_when_off=False are left out until configured."""
    configured = {provider["id"]: provider for provider in configured_providers()}
    return [{**provider, "available": provider["id"] in configured,
             "login_url": configured.get(provider["id"], {}).get("login_url", "")}
            for provider in PROVIDERS if provider["id"] in configured or provider["show_when_off"]]


def linked_accounts(user):
    """The Google/Microsoft accounts linked to this user: {provider id: SocialAccount}."""
    if not settings.SOCIAL_LOGIN_INSTALLED:
        return {}
    from allauth.socialaccount.models import SocialAccount

    return {account.provider: account for account in SocialAccount.objects.filter(user=user)}


def sign_in_methods(user):
    """How many ways this user can sign in (a usable password counts as one)."""
    return int(user.has_usable_password()) + len(linked_accounts(user))
