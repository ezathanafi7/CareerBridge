"""Tests for interview details and messages sent with a status change, and the "New message" tag."""
from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.testing import make_employer, make_job, make_jobseeker

from .models import ApplicationStatus
from .services import change_status, submit_application


class InterviewMessageTests(TestCase):
    def setUp(self):
        self.employer = make_employer()
        self.seeker = make_jobseeker()
        profile = self.seeker.jobseeker_profile
        self.application = submit_application(make_job(self.employer), profile, profile.profile_resume)
        self.url = reverse("applications:update_status", args=[self.application.id])
        self.date = timezone.localdate() + timedelta(days=7)

    def shortlist_with_interview(self):
        self.client.force_login(self.employer)
        return self.client.post(self.url, {
            "status": "shortlisted", "interview_date": self.date.isoformat(), "interview_time": "10:00",
            "interview_location": "Level 12, Menara GreenLeaf, Kuala Lumpur", "message": "Bring your IC."})

    def test_details_saved_and_shown_to_the_applicant_once_as_new(self):
        self.shortlist_with_interview()
        entry = self.application.history.last()
        self.assertEqual((entry.new_status, entry.interview_location, entry.message),
                         ("shortlisted", "Level 12, Menara GreenLeaf, Kuala Lumpur", "Bring your IC."))

        self.client.force_login(self.seeker)
        listing = self.client.get(reverse("applications:my_applications"))
        self.assertContains(listing, "New message")
        page = self.client.get(reverse("applications:history", args=[self.application.id]))
        self.assertContains(page, "Interview with")
        self.assertContains(page, "Copy location")
        self.assertContains(page, "Bring your IC.")
        # Opening the application marks the message as read
        self.assertNotContains(self.client.get(reverse("applications:my_applications")), "New message")
        self.assertNotContains(self.client.get(reverse("core:dashboard")), "New message")

    def test_details_are_optional_and_validated(self):
        self.client.force_login(self.employer)
        self.client.post(self.url, {"status": "shortlisted"})
        self.assertFalse(self.application.history.last().has_note)
        past = (timezone.localdate() - timedelta(days=1)).isoformat()
        response = self.client.post(self.url, {"status": "shortlisted", "interview_date": past})
        self.assertContains(response, "The interview date cannot be in the past.")
        response = self.client.post(self.url, {"status": "shortlisted", "interview_time": "10:00"})
        self.assertContains(response, "Choose the interview date too.")

    def test_message_without_status_change_and_through_confirmation(self):
        self.shortlist_with_interview()
        self.client.post(self.url, {"status": "shortlisted", "message": "New time: 11:00."})
        self.assertEqual(self.application.history.last().message, "New time: 11:00.")
        # Accepting asks for confirmation first; the message is carried through it
        response = self.client.post(self.url, {"status": "accepted", "message": "Welcome aboard!"})
        self.assertContains(response, 'value="Welcome aboard!"')
        self.client.post(self.url, {"status": "accepted", "message": "Welcome aboard!", "confirmed": "yes"})
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, ApplicationStatus.ACCEPTED)
        self.assertEqual(self.application.history.last().message, "Welcome aboard!")

    def test_other_job_seekers_cannot_see_the_message(self):
        self.shortlist_with_interview()
        self.client.force_login(make_jobseeker())
        self.assertEqual(self.client.get(reverse("applications:history", args=[self.application.id])).status_code, 404)

    def test_interviews_are_only_for_shortlisted_applicants(self):
        self.client.force_login(self.employer)
        for status in ("pending", "accepted", "rejected"):
            for details in ({"interview_date": self.date.isoformat()}, {"interview_location": "KL"}):
                response = self.client.post(self.url, {"status": status, **details})
                self.assertContains(response, "Choose Shortlisted to send interview details")
        self.assertEqual(self.application.history.count(), 1)
        self.client.post(self.url, {"status": "pending", "message": "We are still reviewing."})  # a message is always possible
        self.assertEqual(self.application.history.last().message, "We are still reviewing.")
        with self.assertRaises(ValueError):
            change_status(self.application, "pending", self.employer, {"interview_date": self.date})

    def test_interview_card_goes_away_when_no_longer_shortlisted(self):
        self.shortlist_with_interview()
        self.client.post(self.url, {"status": "pending"})
        self.client.force_login(self.seeker)
        page = self.client.get(reverse("applications:history", args=[self.application.id]))
        self.assertNotContains(page, "Interview with")
        self.assertContains(page, "Menara GreenLeaf")  # still in the history

    def test_both_sides_see_the_same_history(self):
        self.shortlist_with_interview()
        self.client.post(self.url, {"status": "shortlisted", "interview_date": self.date.isoformat()})

        def history(user, name):
            self.client.force_login(user)
            page = self.client.get(reverse(name, args=[self.application.id])).content.decode()
            return page[page.index('aria-labelledby="history-title"'):page.index("</ol>", page.index('class="timeline"'))]
        employer_sees = history(self.employer, "applications:applicant_detail")
        self.assertEqual(employer_sees, history(self.seeker, "applications:history"))
        for text in ("Application submitted", "Moved to", "Interview details sent", f"by {self.employer.company.company_name}"):
            self.assertIn(text, employer_sees)

    def test_interview_stays_on_top_after_a_newer_message(self):
        self.shortlist_with_interview()
        self.client.post(self.url, {"status": "shortlisted", "message": "Please bring your transcript."})
        self.assertContains(self.client.get(reverse("applications:applicant_detail", args=[self.application.id])), "Interview sent:")
        self.client.force_login(self.seeker)
        page = self.client.get(reverse("applications:history", args=[self.application.id]))
        self.assertContains(page, "Interview with")
        self.assertContains(page, "Copy location")
        self.assertContains(page, "Latest message from")
