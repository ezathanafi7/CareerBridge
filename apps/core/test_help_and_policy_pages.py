"""Tests for the footer, help, support and policy pages, the home page and the dashboards' next steps."""
import re

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse


from apps.accounts.models import Role
from apps.core.testing import make_admin, make_employer, make_fair, make_job, make_jobseeker, make_user

from .models import SupportRequest, SupportTopic

FOOTER = re.compile(r'<footer class="cb-footer.*?</footer>', re.S)
HREF = re.compile(r'href="([^"#]+)"')


class FooterTests(TestCase):
    """Every link in the footer works for every kind of visitor, and nobody sees another role's actions."""

    def footer_links(self, page):
        footer = FOOTER.search(self.client.get(page, follow=True).content.decode()).group(0)
        return [link.replace("&amp;", "&") for link in HREF.findall(footer)]

    def check_all_links_work(self):
        links = self.footer_links(reverse("core:home"))
        self.assertGreater(len(links), 10)
        for link in links:
            response = self.client.get(link, follow=True)
            self.assertEqual(response.status_code, 200, link)
        return links

    def test_visitor(self):
        links = self.check_all_links_work()
        self.assertNotIn(reverse("jobs:create"), links)  # only through sign-in with a safe return address
        self.assertIn(f"{reverse('accounts:login')}?next={reverse('jobs:create')}", links)

    def test_job_seeker(self):
        self.client.force_login(make_jobseeker())
        links = self.check_all_links_work()
        self.assertIn(reverse("applications:my_applications"), links)
        self.assertNotIn(reverse("jobs:create"), links)

    def test_employer(self):
        self.client.force_login(make_employer())
        links = self.check_all_links_work()
        self.assertIn(reverse("jobs:create"), links)
        self.assertNotIn(reverse("applications:my_applications"), links)

    def test_admin(self):
        self.client.force_login(make_admin())
        links = self.check_all_links_work()
        self.assertNotIn(reverse("jobs:create"), links)


class InfoPagesTests(TestCase):
    def test_pages_open_for_visitors(self):
        for name in ("about", "help", "contact", "report", "accessibility", "privacy", "terms", "cookies",
                     "ai_processing", "for_employers"):
            self.assertEqual(self.client.get(reverse(f"core:{name}")).status_code, 200, name)

    def test_privacy_and_ai_pages_describe_gemini_processing(self):
        self.assertContains(self.client.get(reverse("core:ai_processing")), "Gemini")
        self.assertContains(self.client.get(reverse("core:privacy")), "Personal Data Protection Act 2010")

    def test_cookie_notice_lists_the_cookies_in_use(self):
        response = self.client.get(reverse("core:cookies"))
        for name in ("sessionid", "csrftoken", "messages"):
            self.assertContains(response, name)


class SupportTests(TestCase):
    url = reverse("core:contact")

    def setUp(self):
        cache.clear()

    def data(self, **overrides):
        return {"name": "Aina", "email": "aina@example.com", "topic": SupportTopic.ACCOUNT, "page_link": "",
                "message": "I can't find the reset email.", **overrides}

    def test_message_is_saved_with_honest_feedback(self):
        response = self.client.post(self.url, self.data(), follow=True)
        self.assertContains(response, "Message saved")
        self.assertEqual(SupportRequest.objects.get().topic, SupportTopic.ACCOUNT)
        self.assertEqual(len(mail.outbox), 0)  # no support address configured: nothing is emailed

    @override_settings(SUPPORT_EMAIL="support@example.org")
    def test_support_address_is_notified_when_configured(self):
        self.client.post(self.url, self.data())
        self.assertEqual(mail.outbox[0].to, ["support@example.org"])

    def test_report_a_concern_starts_with_the_concern_topic_and_page(self):
        response = self.client.get(reverse("core:report") + "?link=/jobs/5/")
        self.assertContains(response, f'value="{SupportTopic.CONCERN}" selected')
        self.assertContains(response, 'value="/jobs/5/"')

    def test_signed_in_user_fields_are_filled_in(self):
        self.client.force_login(make_jobseeker(email="siti@example.com"))
        self.assertContains(self.client.get(self.url), 'value="siti@example.com"')

    def test_validation_and_rate_limit(self):
        response = self.client.post(self.url, self.data(message="", page_link="javascript:alert(1)"))
        self.assertContains(response, "Please check these 2 fields")
        for _ in range(5):
            self.client.post(self.url, self.data())
        self.assertEqual(self.client.post(self.url, self.data()).status_code, 429)

    def test_only_admins_read_support_messages(self):
        item = SupportRequest.objects.create(name="A", email="a@example.com", topic="other", message="Hi")
        for user in (make_jobseeker(), make_employer()):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("administration:support")).status_code, 403)
        admin = make_admin()
        self.client.force_login(admin)
        self.assertContains(self.client.get(reverse("administration:support")), "a@example.com")
        self.client.post(reverse("administration:support_detail", args=[item.id]), {"action": "resolve"})
        item.refresh_from_db()
        self.assertEqual((item.status, item.resolved_by), ("resolved", admin))

    def test_external_links_are_not_clickable_for_the_admin(self):
        item = SupportRequest.objects.create(name="A", email="a@example.com", topic="concern", message="Hi",
                                             page_link="//evil.example/x")
        self.client.force_login(make_admin())
        self.assertNotContains(self.client.get(reverse("administration:support_detail", args=[item.id])),
                               'href="//evil.example/x"')


class HomePageTests(TestCase):
    def test_search_goes_to_the_real_job_list(self):
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, "Find your next role and meet employers at career fairs.")
        self.assertContains(response, f'action="{reverse("jobs:list")}"')

    def test_sections_appear_only_with_data(self):
        response = self.client.get(reverse("core:home"))
        self.assertNotContains(response, "Recent vacancies")
        self.assertNotContains(response, "Upcoming career fairs")
        make_job(make_employer(), title="Data Analyst")
        make_fair()
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, "Data Analyst")
        self.assertContains(response, "Upcoming career fairs")


class DashboardSetupPanelTests(TestCase):
    def test_setup_panel_lists_what_is_missing(self):
        user = make_jobseeker(with_resume=False)  # education, field and skills are filled in
        self.client.force_login(user)
        response = self.client.get(reverse("core:dashboard"))
        self.assertContains(response, "Set up your profile")
        self.assertContains(response, "3 of 4 done")
        self.assertContains(response, f'href="{reverse("accounts:profile")}#id_resume">Upload resume (PDF)</a>')
        self.assertNotContains(response, "Check my resume</a>")  # quick actions appear only when set-up is complete
        self.assertNotContains(response, "{#")  # no template comment shown as text

    def test_setup_panel_disappears_when_complete(self):
        user = make_jobseeker()  # with a resume: all four items done
        self.client.force_login(user)
        response = self.client.get(reverse("core:dashboard"))
        self.assertNotContains(response, "Set up your profile")
        self.assertContains(response, "Welcome back")
        self.assertContains(response, "Check my resume")

    def test_employer_sees_applications_waiting_for_review(self):
        from apps.applications.models import Application

        employer = make_employer()
        seeker = make_jobseeker()
        job = make_job(employer, days=3)
        profile = seeker.jobseeker_profile
        Application.objects.create(job=job, applicant=profile, resume=profile.profile_resume)
        self.client.force_login(employer)
        response = self.client.get(reverse("core:dashboard"))
        self.assertContains(response, "1 applicant to review")
        self.assertContains(response, "Vacancy closes")
        self.assertContains(response, f"{job.title}, 1 application so far")


class FairCalendarTests(TestCase):
    def test_published_fair_downloads_as_ics(self):
        fair = make_fair()
        response = self.client.get(reverse("career_fairs:calendar", args=[fair.id]))
        self.assertEqual(response["Content-Type"], "text/calendar; charset=utf-8")
        body = response.content.decode()
        self.assertIn("SUMMARY:Career Fair", body)
        self.assertIn("DTSTART:", body)
        self.assertTrue(body.endswith("END:VCALENDAR\r\n"))

    def test_draft_fair_has_no_calendar(self):
        from apps.career_fairs.models import FairStatus

        fair = make_fair(status=FairStatus.DRAFT)
        self.assertEqual(self.client.get(reverse("career_fairs:calendar", args=[fair.id])).status_code, 404)


class NavigationTests(TestCase):
    def test_visitor_menu(self):
        response = self.client.get(reverse("jobs:list"))
        for text in ("Find Jobs", "Companies", "Career Fairs", "Help", "Sign in", "Create account"):
            self.assertContains(response, text)

    def test_signed_in_menu_has_account_security_and_sign_out(self):
        for user in (make_jobseeker(), make_employer(), make_user(Role.ADMIN, "a2@example.com")):
            self.client.force_login(user)
            response = self.client.get(reverse("core:help"))
            self.assertContains(response, reverse("accounts:security"))
            self.assertContains(response, "Sign out")
