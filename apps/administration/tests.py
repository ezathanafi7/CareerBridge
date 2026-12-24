"""Tests for Module 6 - Administration (F19 - F22)."""
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.ai_tools.models import AISettingChange, AISettings
from apps.applications.services import submit_application
from apps.core.testing import make_admin, make_employer, make_job, make_jobseeker
from apps.jobs.models import JobPosting


class AdminTests(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.client.force_login(self.admin)

    def test_dashboard_totals_and_admin_only(self):
        employer = make_employer()
        make_job(employer)
        make_job(employer, is_hidden=True)
        make_jobseeker()
        response = self.client.get(reverse("administration:dashboard"))
        tiles = {tile["key"]: tile for tile in response.context["tiles"]}
        self.assertEqual([part["count"] for part in tiles["users"]["parts"]], [1, 1])   # job seekers, employers
        self.assertEqual(tiles["postings"]["parts"][0]["count"], 1)                       # open (the hidden one is not)
        self.assertEqual(tiles["applications"]["total"], 0)
        self.assertEqual([tile["key"] for tile in response.context["tiles"]], ["users", "applications", "postings", "fairs"])
        week = response.context["chart_data"]["ranges"]["week"]
        self.assertEqual((len(week["labels"]), week["unit"], week["added"]["users"]), (7, "per day", 2))
        self.assertEqual(list(response.context["chart_data"]["ranges"]), ["all", "year", "month", "week"])
        self.assertContains(response, 'id="dashboard-data"')
        self.client.force_login(employer)
        self.assertEqual(self.client.get(reverse("administration:dashboard")).status_code, 403)

    def test_search_filter_deactivate_reactivate(self):
        seeker = make_jobseeker(email="findme@example.com")
        make_employer()
        users = self.client.get(reverse("administration:users"), {"q": "findme"}).context["page_obj"]
        self.assertEqual(list(users), [seeker])
        users = self.client.get(reverse("administration:users"), {"role": "employer"}).context["page_obj"]
        self.assertEqual(len(users), 1)
        self.client.post(reverse("administration:deactivate_user", args=[seeker.id]))
        seeker.refresh_from_db()
        self.assertFalse(seeker.is_active)
        self.client.post(reverse("administration:reactivate_user", args=[seeker.id]))
        seeker.refresh_from_db()
        self.assertTrue(seeker.is_active)

    def test_status_filters(self):
        seeker = make_jobseeker()
        seeker.is_active = False
        seeker.save()
        users = self.client.get(reverse("administration:users"), {"status": "deactivated"}).context["page_obj"]
        self.assertEqual(list(users), [seeker])
        employer = make_employer()
        make_job(employer, is_hidden=True)
        make_job(employer, title="Open one")
        postings = self.client.get(reverse("administration:postings"), {"status": "hidden"}).context["page_obj"]
        self.assertEqual(len(postings), 1)
        postings = self.client.get(reverse("administration:postings"), {"status": "published", "q": "open"})
        self.assertEqual([j.title for j in postings.context["page_obj"]], ["Open one"])

    def test_application_list_filters(self):
        seeker = make_jobseeker()
        employer = make_employer()
        resume = seeker.jobseeker_profile.profile_resume
        submit_application(make_job(employer, title="Data Analyst"), seeker.jobseeker_profile, resume)
        submit_application(make_job(employer), seeker.jobseeker_profile, resume)
        url = reverse("administration:applications")
        self.assertEqual(len(self.client.get(url).context["page_obj"]), 2)
        found = self.client.get(url, {"q": "analyst", "status": "pending"}).context["page_obj"]
        self.assertEqual([a.job.title for a in found], ["Data Analyst"])
        self.assertEqual(len(self.client.get(url, {"status": "accepted"}).context["page_obj"]), 0)
        oldest_first = self.client.get(url, {"sort": "oldest"}).context["page_obj"]
        self.assertEqual(oldest_first[0].job.title, "Data Analyst")

    def test_user_sort_by_name(self):
        make_jobseeker(email="zed@example.com")
        User.objects.filter(email="zed@example.com").update(full_name="Zainal")
        make_employer()
        names = [u.full_name for u in self.client.get(reverse("administration:users"), {"sort": "name"}).context["page_obj"]]
        self.assertEqual(names, sorted(names))

    def test_detail_hides_password(self):
        seeker = make_jobseeker()
        response = self.client.get(reverse("administration:user_detail", args=[seeker.id]))
        self.assertNotContains(response, seeker.password)

    def test_delete_needs_confirmation_and_not_self(self):
        seeker = make_jobseeker()
        submit_application(make_job(make_employer()), seeker.jobseeker_profile, seeker.jobseeker_profile.profile_resume)
        url = reverse("administration:delete_user", args=[seeker.id])
        self.assertContains(self.client.get(url), "Delete this account?")
        self.client.post(url)
        self.assertFalse(User.objects.filter(id=seeker.id).exists())
        self.client.post(reverse("administration:delete_user", args=[self.admin.id]))
        self.assertTrue(User.objects.filter(id=self.admin.id).exists())

    def test_hide_needs_reason_and_restore(self):
        job = make_job(make_employer())
        url = reverse("administration:posting_detail", args=[job.id])
        self.client.post(url, {"reason": ""})
        job.refresh_from_db()
        self.assertFalse(job.is_hidden)
        self.client.post(url, {"reason": "Fake company"})
        job.refresh_from_db()
        self.assertTrue(job.is_hidden)
        self.assertNotIn(job, JobPosting.objects.visible())
        self.client.post(reverse("administration:restore_posting", args=[job.id]))
        job.refresh_from_db()
        self.assertTrue(job.is_open)

    def test_ai_settings_validation_and_audit(self):
        url = reverse("administration:ai_settings")
        base = {"resume_threshold": 70, "analysis_enabled": "on", "generation_enabled": "on",
                "recommendation_enabled": "on", "fair_prep_enabled": "on", "skill_check_enabled": "on"}
        self.client.post(url, {**base, "resume_threshold": 150})
        self.assertEqual(AISettings.load().resume_threshold, 70)
        self.client.post(url, {**base, "resume_threshold": 60, "fair_prep_enabled": ""})
        settings_row = AISettings.load()
        self.assertEqual((settings_row.resume_threshold, settings_row.fair_prep_enabled), (60, False))
        changes = {(c.setting, c.old_value, c.new_value) for c in AISettingChange.objects.all()}
        self.assertEqual(changes, {("Verified resume threshold (%)", "70", "60"),
                                   ("Career fair preparation", "Enabled", "Disabled")})
        self.assertTrue(all(c.changed_by == self.admin for c in AISettingChange.objects.all()))


class DashboardAllRangeTests(SimpleTestCase):
    """"All" picks days, weeks or months from how old the first record is, so a new system's chart is not one dot."""

    def test_split_follows_age_of_first_record(self):
        from datetime import date, timedelta
        from apps.core.charts import buckets as _buckets
        today = date(2026, 12, 20)
        for days_ago, unit, periods in ((0, "per day", 7), (13, "per day", 14), (40, "per week", 6), (400, "per month", 14)):
            starts, labels, found_unit, _ = _buckets("all", today, today - timedelta(days=days_ago))
            self.assertEqual((found_unit, len(labels)), (unit, periods))
