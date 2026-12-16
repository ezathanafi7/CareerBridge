"""Tests for Module 3 - Application Tracking (F09 - F10)."""
from django.test import TestCase
from django.urls import reverse

from apps.core.testing import make_employer, make_job, make_jobseeker

from .models import ApplicationStatus
from .services import change_status, submit_application


class TrackingTests(TestCase):
    def setUp(self):
        self.employer = make_employer()
        self.job = make_job(self.employer)
        self.seeker = make_jobseeker()
        profile = self.seeker.jobseeker_profile
        self.application = submit_application(self.job, profile, profile.profile_resume, "Hi")

    def test_job_seeker_sees_only_own_applications(self):
        other = make_jobseeker()
        self.client.force_login(other)
        self.assertEqual(len(self.client.get(reverse("applications:my_applications")).context["page_obj"]), 0)
        self.assertEqual(self.client.get(reverse("applications:history", args=[self.application.id])).status_code, 404)

    def test_employer_status_change_with_confirmation_and_history(self):
        self.client.force_login(self.employer)
        url = reverse("applications:update_status", args=[self.application.id])
        self.client.post(url, {"status": ApplicationStatus.SHORTLISTED})
        response = self.client.post(url, {"status": ApplicationStatus.ACCEPTED})  # asks first
        self.assertContains(response, "Yes, set to Accepted")
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, ApplicationStatus.SHORTLISTED)
        self.client.post(url, {"status": ApplicationStatus.ACCEPTED, "confirmed": "yes"})
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, ApplicationStatus.ACCEPTED)
        history = list(self.application.history.values_list("old_status", "new_status"))
        self.assertEqual(history, [("", "pending"), ("pending", "shortlisted"), ("shortlisted", "accepted")])
        self.assertEqual(self.application.history.last().changed_by, self.employer)

        self.client.force_login(self.seeker)  # the job seeker sees the new status
        self.assertContains(self.client.get(reverse("applications:my_applications")), "Accepted")

    def test_other_employer_cannot_review(self):
        self.client.force_login(make_employer(company_name="Other"))
        self.assertEqual(self.client.get(reverse("applications:applicant_detail", args=[self.application.id])).status_code, 404)
        self.client.post(reverse("applications:update_status", args=[self.application.id]),
                         {"status": ApplicationStatus.REJECTED, "confirmed": "yes"})
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, ApplicationStatus.PENDING)

    def test_filter_and_empty_messages(self):
        self.client.force_login(self.employer)
        url = reverse("applications:job_applicants", args=[self.job.id])
        self.assertContains(self.client.get(url, {"status": "accepted"}), "No applicant matches the selected status.")
        empty_job = make_job(self.employer, title="Nobody")
        self.assertContains(self.client.get(reverse("applications:job_applicants", args=[empty_job.id])),
                            "This vacancy has no applicants yet.")

    def test_unchanged_status_is_not_logged(self):
        self.assertFalse(change_status(self.application, ApplicationStatus.PENDING, self.employer))
        self.assertEqual(self.application.history.count(), 1)
