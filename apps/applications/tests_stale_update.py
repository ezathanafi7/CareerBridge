"""An employer's status update made from an out-of-date page must not overwrite a newer status."""
from django.test import TestCase
from django.urls import reverse

from apps.core.testing import make_employer, make_job, make_jobseeker

from .models import Application


class StaleUpdateTests(TestCase):
    def setUp(self):
        self.employer = make_employer()
        seeker = make_jobseeker()
        profile = seeker.jobseeker_profile
        self.application = Application.objects.create(job=make_job(self.employer), applicant=profile,
                                                      resume=profile.profile_resume)
        self.url = reverse("applications:update_status", args=[self.application.id])
        self.client.force_login(self.employer)

    def test_update_from_an_old_page_is_refused_with_a_message(self):
        Application.objects.filter(id=self.application.id).update(status="shortlisted")  # changed in another tab
        response = self.client.post(self.url, {"status": "rejected", "confirmed": "yes", "seen_status": "pending"},
                                    follow=True)
        self.assertContains(response, "was changed to Shortlisted after you opened the page")
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, "shortlisted")

    def test_confirm_step_names_the_applicant_and_vacancy(self):
        response = self.client.post(self.url, {"status": "accepted", "seen_status": "pending"})
        self.assertContains(response, self.application.applicant.user.email)
        self.assertContains(response, self.application.job.title)
        self.assertContains(response, "This is a final decision.")

    def test_update_from_a_current_page_works(self):
        self.client.post(self.url, {"status": "shortlisted", "seen_status": "pending"})
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, "shortlisted")
