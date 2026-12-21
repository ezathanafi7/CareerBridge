"""Tests for saved jobs (enhancement beyond F01-F22) and the job discovery improvements."""
from django.test import TestCase
from django.urls import reverse

from apps.core.testing import make_employer, make_job, make_jobseeker

from .models import JobPosting, JobStatus, SavedJob


class SavedJobTests(TestCase):
    def setUp(self):
        self.employer = make_employer()
        self.job = make_job(self.employer, title="Data Analyst")
        self.seeker = make_jobseeker()
        self.url = reverse("jobs:toggle_saved", args=[self.job.id])

    def test_save_and_unsave_with_a_normal_form_post(self):
        self.client.force_login(self.seeker)
        response = self.client.post(self.url, {"next": reverse("jobs:list")})
        self.assertRedirects(response, reverse("jobs:list"))
        self.assertTrue(SavedJob.objects.filter(job=self.job).exists())
        self.assertContains(self.client.get(reverse("jobs:saved")), "Data Analyst")
        self.client.post(self.url)
        self.assertFalse(SavedJob.objects.exists())

    def test_saving_twice_quickly_keeps_one_record(self):
        self.client.force_login(self.seeker)
        SavedJob.objects.create(job_seeker=self.seeker.jobseeker_profile, job=self.job)
        self.client.post(self.url)  # second click removes it (toggle), never duplicates
        self.client.post(self.url)
        self.assertEqual(SavedJob.objects.count(), 1)

    def test_only_job_seekers_can_save_and_only_by_post(self):
        self.client.force_login(self.seeker)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.client.force_login(self.employer)
        self.assertEqual(self.client.post(self.url).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.post(self.url).status_code, 302)
        self.assertFalse(SavedJob.objects.exists())

    def test_closed_job_cannot_be_saved_but_stays_listed_as_closed(self):
        self.client.force_login(self.seeker)
        self.client.post(self.url)
        JobPosting.objects.filter(id=self.job.id).update(status=JobStatus.CLOSED)
        page = self.client.get(reverse("jobs:saved"))
        self.assertContains(page, "Closed")
        self.assertNotContains(page, reverse("jobs:apply", args=[self.job.id]))
        other = make_job(self.employer, title="Old job", status=JobStatus.CLOSED)
        self.client.post(reverse("jobs:toggle_saved", args=[other.id]))
        self.assertFalse(SavedJob.objects.filter(job=other).exists())

    def test_saved_list_is_private(self):
        SavedJob.objects.create(job_seeker=self.seeker.jobseeker_profile, job=self.job)
        self.client.force_login(make_jobseeker(email="other@example.com"))
        self.assertNotContains(self.client.get(reverse("jobs:saved")), "Data Analyst")

    def test_job_list_shows_the_saved_state(self):
        SavedJob.objects.create(job_seeker=self.seeker.jobseeker_profile, job=self.job)
        self.client.force_login(self.seeker)
        self.assertContains(self.client.get(reverse("jobs:list")), 'aria-pressed="true"')


class DiscoveryTests(TestCase):
    def setUp(self):
        self.employer = make_employer()
        self.job = make_job(self.employer, title="Data Analyst", location="Penang")

    def test_filter_chips_and_result_count(self):
        response = self.client.get(reverse("jobs:list"), {"q": "Analyst", "location": "Penang"})
        self.assertContains(response, "1 vacancy found")
        self.assertContains(response, "Location: Penang")
        self.assertContains(response, "Clear all")

    def test_zero_results_suggest_removing_a_filter(self):
        response = self.client.get(reverse("jobs:list"), {"q": "Astronaut", "location": "Penang"})
        self.assertContains(response, "Try removing one filter")
        self.assertContains(response, "Remove “Keyword: Astronaut”")

    def test_back_to_results_keeps_the_search_and_rejects_other_sites(self):
        back = "/jobs/?q=Analyst&page=1"
        response = self.client.get(reverse("jobs:detail", args=[self.job.id]), {"back": back})
        self.assertContains(response, 'href="/jobs/?q=Analyst&amp;page=1"')
        response = self.client.get(reverse("jobs:detail", args=[self.job.id]), {"back": "//evil.example"})
        self.assertNotContains(response, "evil.example")

    def test_salary_shows_not_stated_instead_of_a_guess(self):
        self.assertContains(self.client.get(reverse("jobs:detail", args=[self.job.id])), "Not stated")

    def test_preview_shows_the_vacancy_without_saving_it(self):
        self.client.force_login(self.employer)
        data = {"title": "Preview Role", "description": "Do things.", "requirements": "", "skills_required": "Python",
                "field_of_study": self.job.field_of_study, "job_type": "full_time", "location": "KL",
                "salary_min": "", "salary_max": "", "closing_date": self.job.closing_date.isoformat(),
                "status": JobStatus.PUBLISHED, "preview": "1"}
        response = self.client.post(reverse("jobs:create"), data)
        self.assertContains(response, "Preview: how job seekers will see it")
        self.assertFalse(JobPosting.objects.filter(title="Preview Role").exists())
        data.pop("preview")
        self.client.post(reverse("jobs:create"), data)
        self.assertTrue(JobPosting.objects.filter(title="Preview Role").exists())
