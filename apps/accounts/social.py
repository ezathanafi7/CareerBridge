"""Google and Microsoft sign-in (F01 and F02 extensions), built on django-allauth.

CareerBridge keeps its own email/password pages. django-allauth only handles the provider part:
the redirect to Google or Microsoft, checking their answer (state, PKCE, ID token) and remembering which
provider account belongs to which CareerBridge user (SocialAccount). The rules below decide what happens next:

* A new person must choose Job Seeker or Employer on "One more step" before any account exists.
* An existing account is never joined to a provider account just because the email matches: the person signs in
  with their password first and links the provider on Account security.
* Admin accounts and deactivated accounts cannot use provider sign-in.
"""
from django import forms
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, resolve_url

from allauth.account.adapter import DefaultAccountAdapter
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from allauth.socialaccount.forms import SignupForm as AllauthSocialSignupForm

from apps.core.forms import StyledFormMixin

from .models import Role, User, UserManager
from .services import create_profile_for

# The backend that loads the signed-in user on every request. django-axes' backend only counts failed passwords,
# so it must not be chosen for a provider sign-in.
MODEL_BACKEND = "django.contrib.auth.backends.ModelBackend"


def stop(request, message, to="accounts:login"):
    """Abort the provider flow with a message the person can act on."""
    messages.error(request, message)
    raise ImmediateHttpResponse(redirect(to))


def provider_email(sociallogin):
    """(email, verified) as reported by the provider, or ("", False)."""
    for address in sociallogin.email_addresses:
        if address.email:
            return UserManager.normalize_email(address.email), bool(address.verified)
    email = UserManager.normalize_email(getattr(sociallogin.user, "email", ""))
    return email, False


class AccountAdapter(DefaultAccountAdapter):
    """Only used by allauth for provider sign-ups and sign-ins (CareerBridge has its own login and register views)."""

    def is_open_for_signup(self, request):
        return True

    def get_login_redirect_url(self, request):
        return resolve_url("core:dashboard")

    def login(self, request, user):
        user.backend = MODEL_BACKEND
        super().login(request, user)

    def save_user(self, request, user, form, commit=True):
        """Copy the person's name and chosen role onto the new user before it is first saved."""
        data = form.cleaned_data
        user.full_name = data["full_name"]
        user.role = data["role"]  # only Job Seeker or Employer can reach here (see SocialSignupForm)
        return super().save_user(request, user, form, commit=commit)


class SocialAccountAdapter(DefaultSocialAccountAdapter):
    def pre_social_login(self, request, sociallogin):
        provider = sociallogin.provider.name
        if sociallogin.is_existing:  # a returning person: their account keeps its role and data
            if sociallogin.user.is_portal_admin:
                stop(request, "Admin accounts sign in with their email and password only.")
            return  # deactivated accounts are stopped by allauth (account/account_inactive.html)

        if request.user.is_authenticated:  # linking a provider from Account security
            if request.user.is_portal_admin:
                stop(request, "Admin accounts cannot link Google or Microsoft sign-in.", to="accounts:security")
            return

        email, verified = provider_email(sociallogin)
        if not email:
            stop(request, f"{provider} did not share an email address, so we can't create your account. "
                          "Allow CareerBridge to see your email address, or register with your email and a password.")
        if sociallogin.provider.id == "google" and not verified:
            stop(request, "Your Google account's email address isn't verified yet. Verify it with Google first, "
                          "or register with your email and a password.")
        if User.objects.filter(email=email).exists():
            # Never join accounts on a matching email alone: the owner must prove it is theirs first.
            stop(request, f"An account already uses {email}. Log in with your email and password, then link "
                          f"{provider} under Account security.")

    def is_open_for_signup(self, request, sociallogin):
        return True

    def populate_user(self, request, sociallogin, data):
        user = super().populate_user(request, sociallogin, data)
        name = " ".join(part for part in (data.get("first_name"), data.get("last_name")) if part)
        user.full_name = (data.get("name") or name or "").strip()[:100]
        user.email = UserManager.normalize_email(user.email)
        return user

    def get_signup_form_initial_data(self, sociallogin):
        initial = super().get_signup_form_initial_data(sociallogin)
        initial["full_name"] = sociallogin.user.full_name
        return initial

    def save_user(self, request, sociallogin, form=None):
        """Create the user, link the provider account and create the matching profile: all of it, or none of it."""
        with transaction.atomic():
            user = super().save_user(request, sociallogin, form)
            company_name = (form.cleaned_data.get("company_name") or "").strip() if form else ""
            create_profile_for(user, company_name)
        return user

    def get_connect_redirect_url(self, request, socialaccount):
        return resolve_url("accounts:security")


class SocialSignupForm(StyledFormMixin, AllauthSocialSignupForm):
    """'One more step' after the first Google or Microsoft sign-in: name, role and (employers) company name."""

    full_name = forms.CharField(max_length=100, label="Full name")
    role = forms.ChoiceField(
        label="I am a",
        choices=[(Role.JOB_SEEKER, "Job Seeker"), (Role.EMPLOYER, "Employer")],
        widget=forms.RadioSelect,
        help_text="Job Seekers look for vacancies and career fairs. Employers post vacancies and review applicants. "
                  "You can't change this later.",
    )
    company_name = forms.CharField(max_length=200, required=False,
                                   help_text="Employers only: the name job seekers will see.")

    field_order = ["email", "full_name", "role", "company_name"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields.pop("username", None)
        # The email comes from the provider and cannot be changed here.
        self.fields["email"].disabled = True
        self.fields["email"].help_text = "From your provider account. It becomes your CareerBridge sign-in email."

    def clean_full_name(self):
        name = self.cleaned_data["full_name"].strip()
        if not name:
            raise forms.ValidationError("This field is required.")
        return name

    def clean_role(self):
        role = self.cleaned_data["role"]
        if role not in (Role.JOB_SEEKER, Role.EMPLOYER):  # checked on the server too, never trusted from the browser
            raise forms.ValidationError("Choose Job Seeker or Employer.")
        return role

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("role") == Role.EMPLOYER and not (cleaned.get("company_name") or "").strip():
            self.add_error("company_name", "Enter your company name.")
        return cleaned

    def save(self, request):
        try:
            return super().save(request)
        except IntegrityError:
            # Someone registered the same email a moment ago (two tabs, or two people at once).
            stop(request, "An account with this email was just created. Log in with it instead.")
