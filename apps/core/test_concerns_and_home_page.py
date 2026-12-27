"""Tests for the footer, Report a Concern (F24), the home page, the dashboards and the navigation menu."""
import re

from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Role
from apps.core.testing import make_admin, make_employer, make_fair, make_job, make_jobseeker, make_user

from .models import ConcernReport

FOOTER = re.compile(r'<footer class="cb-footer.*?</footer>', re.S)
HREF = re.compile(r'href="([^"#]+)"')


class FooterTests(TestCase):
    def test_footer_has_only_report_a_concern_for_every_role(self):
        """Visitors, job seekers, employers and the Admin all see the same single link, and it opens."""
        for user in (None, make_jobseeker(), make_employer(), make_admin()):
            if user:
                self.client.force_login(user)
            page = self.client.get(reverse("core:home"), follow=True).content.decode()
            links = HREF.findall(FOOTER.search(page).group(0))
            self.assertEqual(links, [reverse("core:report")])
            self.assertEqual(self.client.get(links[0]).status_code, 200)


class ReportConcernTests(TestCase):
    url = reverse("core:report")

    def setUp(self):
        cache.clear()   # starts the limit of five reports an hour again for each test

    def data(self, **overrides):
        return {"name": "Aina", "email": "aina@example.com", "page_link": "",
                "message": "This employer asks for payment.", **overrides}

    def test_visitor_report_is_saved_and_no_email_is_sent(self):
        response = self.client.post(self.url, self.data(), follow=True)
        self.assertContains(response, "Report saved")
        concern = ConcernReport.objects.get()
        self.assertEqual((concern.user, concern.status), (None, "new"))
        self.assertEqual(len(mail.outbox), 0)

    def test_signed_in_user_is_filled_in_and_recorded(self):
        user = make_jobseeker(email="siti@example.com")
        self.client.force_login(user)
        self.assertContains(self.client.get(self.url), 'value="siti@example.com"')
        self.client.post(self.url, self.data())
        self.assertEqual(ConcernReport.objects.get().user, user)

    def test_report_this_vacancy_fills_in_the_page_link(self):
        self.assertContains(self.client.get(self.url + "?link=/jobs/5/"), 'value="/jobs/5/"')
        self.assertNotContains(self.client.get(self.url + "?link=//evil.example/x"), "evil.example")

    def test_validation_and_limit_of_five_reports_an_hour(self):
        response = self.client.post(self.url, self.data(message="", page_link="javascript:alert(1)"))
        self.assertContains(response, "Please check these 2 fields")
        for _ in range(5):
            self.client.post(self.url, self.data())
        self.assertEqual(self.client.post(self.url, self.data()).status_code, 429)


class ReviewConcernsTests(TestCase):
    """The Admin's Concerns page (REQ_F211)."""

    def setUp(self):
        self.admin = make_admin()
        self.client.force_login(self.admin)

    def make_concern(self, **values):
        return ConcernReport.objects.create(**{"name": "Ali", "email": "ali@example.com", "message": "Fake vacancy",
                                               **values})

    def test_only_the_admin_can_open_concerns(self):
        concern = self.make_concern()
        for user in (make_jobseeker(), make_employer()):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("administration:concerns")).status_code, 403)
            self.assertEqual(self.client.get(reverse("administration:concern_detail", args=[concern.id])).status_code, 403)

    def test_search_and_filter_by_status(self):
        self.make_concern()
        self.make_concern(email="siti@example.com", status="resolved")
        url = reverse("administration:concerns")
        found = self.client.get(url, {"q": "siti"}).context["page_obj"]
        self.assertEqual([concern.email for concern in found], ["siti@example.com"])
        found = self.client.get(url, {"status": "new"}).context["page_obj"]
        self.assertEqual([concern.email for concern in found], ["ali@example.com"])

    def test_mark_as_resolved_and_new_again(self):
        concern = self.make_concern()
        url = reverse("administration:concern_detail", args=[concern.id])
        self.client.post(url, {"action": "resolve"})
        concern.refresh_from_db()
        self.assertEqual((concern.status, concern.resolved_by), ("resolved", self.admin))
        self.assertIsNotNone(concern.resolved_at)
        self.client.post(url, {"action": "reopen"})
        concern.refresh_from_db()
        self.assertEqual((concern.status, concern.resolved_by, concern.resolved_at), ("new", None, None))

    def test_external_links_are_not_clickable(self):
        concern = self.make_concern(page_link="//evil.example/x")
        response = self.client.get(reverse("administration:concern_detail", args=[concern.id]))
        self.assertNotContains(response, 'href="//evil.example/x"')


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


class NavigationTests(TestCase):
    def test_visitor_menu(self):
        response = self.client.get(reverse("jobs:list"))
        for text in ("Find Jobs", "Companies", "Career Fairs", "Sign in", "Create account"):
            self.assertContains(response, text)

    def test_signed_in_menu_has_account_security_and_sign_out(self):
        for user in (make_jobseeker(), make_employer(), make_user(Role.ADMIN, "a2@example.com")):
            self.client.force_login(user)
            response = self.client.get(reverse("jobs:list"))
            self.assertContains(response, reverse("accounts:security"))
            self.assertContains(response, "Sign out")
