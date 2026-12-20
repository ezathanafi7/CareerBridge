"""Tests for the employer pages: dashboard, My job postings filters and the career fairs page."""
from django.test import TestCase
from django.urls import reverse

from apps.applications.services import submit_application
from apps.career_fairs.models import FairParticipation
from apps.core.testing import make_employer, make_fair, make_job, make_jobseeker

from .models import JobStatus


class MyPostingsFilterTests(TestCase):
    def setUp(self):
        self.employer = make_employer()
        self.client.force_login(self.employer)
        make_job(self.employer, title="Python Developer", location="Penang")
        make_job(self.employer, title="Draft Designer", status=JobStatus.DRAFT)
        make_job(self.employer, title="Closed Accountant", status=JobStatus.CLOSED)

    def titles(self, **query):
        return [job.title for job in self.client.get(reverse("jobs:my_postings"), query).context["page_obj"]]

    def test_status_keyword_and_sort_filters(self):
        self.assertEqual(self.titles(), ["Closed Accountant", "Draft Designer", "Python Developer"])
        self.assertEqual(self.titles(sort="oldest"), ["Python Developer", "Draft Designer", "Closed Accountant"])
        self.assertEqual(self.titles(status="draft"), ["Draft Designer"])
        self.assertEqual(self.titles(q="penang"), ["Python Developer"])
        self.assertEqual(self.titles(status="closed", q="accountant"), ["Closed Accountant"])
        response = self.client.get(reverse("jobs:my_postings"), {"q": "zzz"})
        self.assertContains(response, "No vacancy matches these filters.")

    def test_closed_vacancy_with_applications_has_no_more_actions(self):
        job = make_job(self.employer, title="Data Analyst")
        seeker = make_jobseeker()
        submit_application(job, seeker.jobseeker_profile, seeker.jobseeker_profile.resumes.first())
        job.status = JobStatus.CLOSED
        job.save()
        response = self.client.get(reverse("jobs:my_postings"))
        self.assertContains(response, "Close vacancy", count=2)    # Python Developer and the draft
        self.assertContains(response, "Delete vacancy", count=3)   # every vacancy without applications
        self.assertContains(response, "invisible", count=1)        # Data Analyst: closed and has an application


class EmployerDashboardAndFairsTests(TestCase):
    def setUp(self):
        self.employer = make_employer()
        self.client.force_login(self.employer)

    def test_dashboard_pipeline_and_fair_countdown(self):
        fair = make_fair(days=5)
        FairParticipation.objects.create(fair=fair, company=self.employer.company, booth_purpose="hiring")
        response = self.client.get(reverse("core:dashboard"))
        self.assertContains(response, 'class="breakdown-tile"', count=3)  # job postings, applications, fairs joined
        self.assertContains(response, "1 pending")                         # the fair request
        self.assertContains(response, "In 5 days")
        self.assertContains(response, "Booth not assigned yet")

    def test_fairs_page_lists_upcoming_first_and_empty_box(self):
        later, sooner = make_fair(days=30), make_fair(days=3)
        for fair in (later, sooner):
            FairParticipation.objects.create(fair=fair, company=self.employer.company, booth_purpose="hiring")
        response = self.client.get(reverse("career_fairs:employer_fairs"))
        self.assertEqual([p.fair for p in response.context["participations"]], [sooner, later])
        # Fairs open for employers live on their own page; a fair already joined shows the request instead of "Join"
        open_fair = make_fair(days=40)
        response = self.client.get(reverse("career_fairs:employer_open"))
        self.assertIn(open_fair, response.context["fairs"])
        self.assertContains(response, reverse("career_fairs:join", args=[open_fair.id]))
        self.assertNotContains(response, reverse("career_fairs:join", args=[sooner.id]))
        self.assertContains(response, "Your request:")


class EmployerDashboardChartTests(TestCase):
    """The employer dashboard: tiles split by status, and chart data for every time range."""

    def test_tiles_and_chart_data(self):
        from apps.applications.services import change_status
        employer = make_employer()
        job = make_job(employer)
        profile = make_jobseeker().jobseeker_profile
        application = submit_application(job, profile, profile.resumes.first())
        change_status(application, "shortlisted", employer)
        self.client.force_login(employer)
        response = self.client.get(reverse("core:dashboard"))
        tiles = {t["key"]: t for t in response.context["tiles"]}
        self.assertEqual(list(tiles), ["postings", "applications", "fairs"])
        self.assertEqual(tiles["applications"]["total"], 1)
        self.assertEqual(tiles["applications"]["parts"][1]["count"], 1)        # shortlisted
        week = response.context["chart_data"]["ranges"]["week"]
        self.assertEqual(sum(week["series"]["received"]), 1)
        self.assertEqual(sum(week["series"]["shortlisted"]), 1)
        self.assertEqual(week["by_vacancy"], {"labels": [job.title], "values": [1]})
        self.assertContains(response, reverse("career_fairs:employer_open"))   # Join a career fair
        self.assertContains(response, "Manage fair participation")
        self.assertContains(response, "Manage job postings")


class EmployerFilterTests(TestCase):
    """Filters on Applications received, Career fairs and My participation."""

    def setUp(self):
        self.employer = make_employer()
        self.client.force_login(self.employer)

    def test_received_applications_filters(self):
        analyst, developer = make_job(self.employer, title="Data Analyst"), make_job(self.employer, title="Developer")
        for job, email in ((analyst, "aina@test.my"), (developer, "haziq@test.my")):
            profile = make_jobseeker(email=email).jobseeker_profile
            submit_application(job, profile, profile.resumes.first())
        url = reverse("applications:received")
        self.assertEqual(len(self.client.get(url).context["page_obj"]), 2)
        self.assertEqual(len(self.client.get(url, {"job": analyst.id}).context["page_obj"]), 1)
        self.assertEqual(len(self.client.get(url, {"q": "haziq"}).context["page_obj"]), 1)
        self.assertEqual(len(self.client.get(url, {"status": "pending"}).context["page_obj"]), 2)   # dashboard link
        self.assertContains(self.client.get(url, {"status": "accepted"}), "No application matches these filters.")

    def test_open_fairs_and_participation_filters(self):
        joined, other = make_fair(days=10), make_fair(days=20)
        other.name = "Finance Fair"
        other.save()
        FairParticipation.objects.create(fair=joined, company=self.employer.company, booth_purpose="hiring")
        url = reverse("career_fairs:employer_open")
        self.assertEqual(self.client.get(url, {"show": "joined"}).context["fairs"], [joined])
        self.assertEqual(self.client.get(url, {"show": "not_joined"}).context["fairs"], [other])
        self.assertEqual(self.client.get(url, {"sort": "latest"}).context["fairs"], [other, joined])
        self.assertEqual(self.client.get(url, {"q": "finance"}).context["fairs"], [other])

        url = reverse("career_fairs:employer_fairs")
        self.assertEqual(len(self.client.get(url).context["participations"]), 1)
        self.assertEqual(len(self.client.get(url, {"when": "past"}).context["participations"]), 0)
        self.assertEqual(len(self.client.get(url, {"status": "approved"}).context["participations"]), 0)
        self.assertContains(self.client.get(url, {"status": "approved"}), "No fair matches these filters.")
