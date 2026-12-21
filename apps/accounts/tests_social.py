"""Tests for Google and Microsoft sign-in rules (F01/F02 extensions).

They need django-allauth (pip install -r requirements.txt) and are skipped when it is missing. They check
CareerBridge's own rules with stand-in provider answers: no real Google or Microsoft account is contacted.
"""
from types import SimpleNamespace
from unittest import skipUnless

from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.middleware import SessionMiddleware
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from apps.core.testing import make_admin, make_jobseeker

from .models import User

INSTALLED = settings.SOCIAL_LOGIN_INSTALLED


def fake_login(provider_id="google", email="new@example.com", verified=True, existing_user=None):
    """A stand-in for allauth's SocialLogin with only what CareerBridge's rules read."""
    provider = SimpleNamespace(id=provider_id, name=provider_id.title())
    addresses = [SimpleNamespace(email=email, verified=verified)] if email else []
    return SimpleNamespace(provider=provider, is_existing=existing_user is not None,
                           user=existing_user or SimpleNamespace(email=email, full_name=""), email_addresses=addresses)


@skipUnless(INSTALLED, "django-allauth is not installed")
class ProviderSignInRuleTests(TestCase):
    def setUp(self):
        from .social import SocialAccountAdapter

        self.adapter = SocialAccountAdapter()

    def request(self, user=None):
        request = RequestFactory().get("/auth/google/login/callback/")
        SessionMiddleware(lambda r: None).process_request(request)
        request.session.save()
        request._messages = FallbackStorage(request)
        request.user = user or AnonymousUser()
        return request

    def assert_stopped(self, sociallogin, user=None):
        from allauth.core.exceptions import ImmediateHttpResponse

        with self.assertRaises(ImmediateHttpResponse) as caught:
            self.adapter.pre_social_login(self.request(user), sociallogin)
        return caught.exception.response

    def test_new_person_with_a_verified_email_continues_to_one_more_step(self):
        self.adapter.pre_social_login(self.request(), fake_login())  # no exception: allauth shows the signup form

    def test_missing_email_is_refused_with_guidance(self):
        response = self.assert_stopped(fake_login(email=""))
        self.assertEqual(response["Location"], reverse("accounts:login"))

    def test_unverified_google_email_is_refused(self):
        self.assert_stopped(fake_login(verified=False))

    def test_matching_email_is_never_merged_automatically(self):
        make_jobseeker(email="taken@example.com")
        self.assert_stopped(fake_login(email="Taken@Example.com"))
        self.assertEqual(User.objects.filter(email="taken@example.com").count(), 1)

    def test_admin_cannot_sign_in_or_link_with_a_provider(self):
        admin = make_admin()
        self.assert_stopped(fake_login(existing_user=admin))
        self.assert_stopped(fake_login(email="another@example.com"), user=admin)

    def test_returning_person_keeps_their_account(self):
        seeker = make_jobseeker(email="back@example.com")
        self.adapter.pre_social_login(self.request(), fake_login(existing_user=seeker))

    def test_signup_form_only_offers_job_seeker_and_employer(self):
        from .social import SocialSignupForm

        choices = [value for value, _ in SocialSignupForm.base_fields["role"].choices]
        self.assertEqual(choices, ["job_seeker", "employer"])

    @override_settings(GOOGLE_CLIENT_ID="test-id", GOOGLE_CLIENT_SECRET="test-secret")
    def test_button_appears_only_when_keys_are_set(self):
        response = self.client.get(reverse("accounts:login"))
        self.assertContains(response, "Continue with Google")
        self.assertContains(response, f'action="{reverse("google_login")}"')
        self.assertNotContains(response, f'action="{reverse("microsoft_login")}"')  # no keys: shown disabled only
        self.assertContains(response, 'disabled aria-describedby="social-unavailable"', count=1)

    def test_allauth_own_password_pages_send_people_to_careerbridge_pages(self):
        self.assertRedirects(self.client.get("/auth/login/"), reverse("accounts:login"), fetch_redirect_response=False)
        self.assertRedirects(self.client.get("/auth/signup/"), reverse("accounts:register"), fetch_redirect_response=False)
