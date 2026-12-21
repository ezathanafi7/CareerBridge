"""Tests for the F02 extensions: forgot password and Account security (change, add and confirm a password)."""
import re
import time

from django.conf import settings
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.core.testing import PASSWORD, make_jobseeker

from .models import User

NEUTRAL = "If an eligible account exists for that email"
NEW_PASSWORD = "Fresh-Pass-2026"


def reset_link(message):
    return re.search(r"https?://[^/\s]+(/accounts/reset/[^\s\"<]+)", message.body).group(1)


class ForgotPasswordTests(TestCase):
    url = reverse("accounts:password_reset")

    def setUp(self):
        cache.clear()  # rate limits count in the cache
        self.user = make_jobseeker(email="aina@example.com", with_resume=False)

    def request_reset(self, email):
        return self.client.post(self.url, {"email": email}, follow=True)

    def test_sign_in_page_links_to_forgot_password(self):
        self.assertContains(self.client.get(reverse("accounts:login")), reverse("accounts:password_reset"))

    def test_valid_account_gets_one_email_with_text_and_html_versions(self):
        response = self.request_reset("Aina@Example.com")
        self.assertContains(response, NEUTRAL)
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["aina@example.com"])
        self.assertEqual(message.subject, "Reset your CareerBridge password")
        self.assertIn("expires after 60 minutes", message.body)
        self.assertEqual(message.alternatives[0][1], "text/html")
        self.assertIn(reset_link(message), message.alternatives[0][0])

    def test_unknown_inactive_and_provider_only_accounts_get_the_same_page_and_no_email(self):
        inactive = make_jobseeker(email="gone@example.com", with_resume=False)
        inactive.is_active = False
        inactive.save()
        social_only = make_jobseeker(email="google@example.com", with_resume=False)
        social_only.set_unusable_password()
        social_only.save()
        for email in ("nobody@example.com", "gone@example.com", "google@example.com"):
            self.assertContains(self.request_reset(email), NEUTRAL)
        self.assertEqual(len(mail.outbox), 0)

    def test_at_most_three_emails_per_address_per_hour(self):
        for _ in range(5):
            self.assertContains(self.request_reset("aina@example.com"), NEUTRAL)
        self.assertEqual(len(mail.outbox), 3)

    def test_too_many_requests_from_one_ip_are_refused(self):
        for _ in range(10):
            self.request_reset("someone@example.com")
        self.assertEqual(self.client.post(self.url, {"email": "x@example.com"}).status_code, 429)

    @override_settings(SITE_URL="https://careerbridge.example.org")
    def test_link_uses_the_configured_public_address(self):
        self.request_reset("aina@example.com")
        self.assertIn("https://careerbridge.example.org/accounts/reset/", mail.outbox[0].body)

    def test_full_reset_works_once_and_signs_in_with_the_new_password(self):
        self.request_reset("aina@example.com")
        link = reset_link(mail.outbox[0])
        page = self.client.get(link, follow=True)  # Django swaps the token for a session and redirects
        self.assertContains(page, "Choose a new password")
        done = self.client.post(page.redirect_chain[-1][0], {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD},
                                follow=True)
        self.assertContains(done, "Password changed")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(NEW_PASSWORD))
        self.assertFalse(self.user.check_password(PASSWORD))
        # The same link can't be used again
        self.assertContains(self.client.get(link, follow=True), "This link can't be used")
        # Signing in with the new password works
        response = self.client.post(reverse("accounts:login"), {"email": "aina@example.com", "password": NEW_PASSWORD})
        self.assertRedirects(response, reverse("core:dashboard"))

    def test_invalid_link_shows_request_again(self):
        response = self.client.get(reverse("accounts:password_reset_confirm", args=["MQ", "bad-token"]), follow=True)
        self.assertContains(response, "Request a new link")

    def test_new_password_must_pass_the_password_rules(self):
        self.request_reset("aina@example.com")
        page = self.client.get(reset_link(mail.outbox[0]), follow=True)
        response = self.client.post(page.redirect_chain[-1][0], {"new_password1": "12345678", "new_password2": "12345678"})
        self.assertContains(response, "Please check")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(PASSWORD))


class AccountSecurityTests(TestCase):
    url = reverse("accounts:security")

    def setUp(self):
        cache.clear()
        self.user = make_jobseeker(email="aina@example.com", with_resume=False)

    def test_needs_sign_in(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={self.url}")

    def test_change_password_keeps_this_session_and_signs_out_others(self):
        other_device = self.client_class()
        other_device.force_login(self.user)
        self.client.post(reverse("accounts:login"), {"email": "aina@example.com", "password": PASSWORD})
        response = self.client.post(self.url, {"action": "change", "old_password": PASSWORD,
                                               "new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD})
        self.assertRedirects(response, self.url)
        self.assertEqual(self.client.get(self.url).status_code, 200)          # still signed in here
        self.assertEqual(other_device.get(self.url).status_code, 302)          # the other device was signed out

    def test_change_password_needs_the_current_password(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, {"action": "change", "old_password": "wrong-one",
                                               "new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD})
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(PASSWORD))

    def test_provider_only_account_adds_a_password_only_after_a_recent_sign_in(self):
        self.user.set_unusable_password()
        self.user.save()
        self.client.force_login(self.user)
        session = self.client.session
        session["auth_time"] = int(time.time()) - settings.RECENT_AUTH_SECONDS - 60  # signed in long ago
        session.save()
        data = {"action": "set", "new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD}
        response = self.client.post(self.url, data)
        self.assertTrue(response["Location"].startswith(reverse("accounts:confirm_identity")))
        self.user.refresh_from_db()
        self.assertFalse(self.user.has_usable_password())  # never set silently

        session = self.client.session
        session["auth_time"] = int(time.time())
        session.save()
        self.assertRedirects(self.client.post(self.url, data), self.url)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(NEW_PASSWORD))

    def test_confirm_identity_with_password_marks_a_recent_sign_in(self):
        self.client.force_login(self.user)
        url = reverse("accounts:confirm_identity") + "?next=" + self.url
        self.assertContains(self.client.post(url, {"password": "wrong"}), "That password is not correct")
        response = self.client.post(url, {"password": PASSWORD})
        self.assertRedirects(response, self.url)
        self.assertGreater(self.client.session["auth_time"], time.time() - 5)

    def test_confirm_identity_ignores_links_to_other_sites(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("accounts:confirm_identity") + "?next=https://evil.example/",
                                    {"password": PASSWORD})
        self.assertRedirects(response, self.url)

    def test_signing_in_records_the_time(self):
        self.client.post(reverse("accounts:login"), {"email": "aina@example.com", "password": PASSWORD})
        self.assertIn("auth_time", self.client.session)

    def test_sign_in_page_shows_unavailable_provider_buttons_without_keys(self):
        """Without keys the buttons are shown disabled with an explanation, never as working forms."""
        for name in ("accounts:login", "accounts:register"):
            response = self.client.get(reverse(name))
            self.assertContains(response, "Continue with Google")
            self.assertNotContains(response, "Continue with Microsoft")  # hidden until its keys are added
            self.assertContains(response, 'disabled aria-describedby="social-unavailable"', count=1)
            self.assertContains(response, "available yet. Please use your email and password.")
            self.assertNotContains(response, 'name="process"')

    def test_pages_without_footer_still_link_to_help_and_policies(self):
        response = self.client.get(reverse("accounts:login"))
        self.assertNotContains(response, 'class="cb-footer')
        for name in ("core:help", "core:privacy", "core:terms", "core:contact"):
            self.assertContains(response, f'href="{reverse(name)}"')
        self.assertContains(self.client.get(reverse("core:home")), 'class="cb-footer')


class AllauthTemplateFileTests(TestCase):
    """The files django-allauth looks for (templates/account/, templates/socialaccount/) must load and point to
    CareerBridge's own pages. This runs without django-allauth installed."""

    def test_allauth_template_files_load(self):
        from django.template.loader import get_template

        for name in ("socialaccount/signup.html", "socialaccount/login.html", "socialaccount/login_cancelled.html",
                     "socialaccount/authentication_error.html", "account/account_inactive.html"):
            with self.subTest(name=name):
                get_template(name)  # raises TemplateSyntaxError if {% extends %} isn't the first tag
