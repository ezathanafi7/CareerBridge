"""Tests for Module 4 - Career Fair Management (F11 - F14)."""
from datetime import time

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.testing import make_admin, make_employer, make_fair, make_job, make_jobseeker

from .models import CareerFair, FairParticipation, FairRegistration, FairStatus, ParticipationStatus
from .services import register_job_seeker


class RegisterForFairTests(TestCase):
    def setUp(self):
        self.seeker = make_jobseeker()
        self.client.force_login(self.seeker)

    def register(self, fair):
        return self.client.post(reverse("career_fairs:register", args=[fair.id]))

    def test_list_shows_only_upcoming_published(self):
        make_fair(status=FairStatus.DRAFT)
        published = make_fair()
        self.assertEqual(list(self.client.get(reverse("career_fairs:list")).context["fairs"]), [published])

    def test_my_registrations_groups(self):
        seeker = make_jobseeker()
        self.client.force_login(seeker)
        coming = make_fair()
        register_job_seeker(coming, seeker.jobseeker_profile)
        url = reverse("career_fairs:my_registrations")
        response = self.client.get(url)
        self.assertEqual([r.fair for r in response.context["registrations"]], [coming])
        self.assertContains(response, "In ")
        CareerFair.objects.filter(id=coming.id).update(status=FairStatus.CANCELLED)
        self.assertEqual(len(self.client.get(url).context["registrations"]), 0)
        self.assertEqual(len(self.client.get(url, {"status": "cancelled"}).context["registrations"]), 1)
        self.assertEqual(len(self.client.get(url, {"status": "all"}).context["registrations"]), 1)
        self.assertEqual(len(self.client.get(url, {"status": "all", "q": "nothing like this"}).context["registrations"]), 0)
        self.assertContains(self.client.get(url, {"status": "past"}), "No fair matches these filters.")

    def test_search_and_type_filter(self):
        onsite = make_fair()
        CareerFair.objects.filter(id=onsite.id).update(name="UniKL Fair")
        virtual = make_fair(virtual_link="https://meet.example.com")
        CareerFair.objects.filter(id=virtual.id).update(name="Online Fair", venue="")
        url = reverse("career_fairs:list")
        self.assertEqual(list(self.client.get(url, {"q": "unikl"}).context["fairs"]), [onsite])
        self.assertEqual(list(self.client.get(url, {"mode": "virtual"}).context["fairs"]), [virtual])
        self.assertEqual(list(self.client.get(url, {"mode": "hybrid"}).context["fairs"]), [])
        later = make_fair(days=40)
        self.assertEqual(list(self.client.get(url).context["fairs"])[-1], later)  # earliest date first
        self.assertEqual(list(self.client.get(url, {"sort": "oldest"}).context["fairs"])[0], later)

    def test_register_once(self):
        fair = make_fair()
        self.register(fair)
        self.register(fair)
        self.assertEqual(FairRegistration.objects.count(), 1)

    def test_deadline_and_capacity(self):
        late = make_fair(deadline_days=-1)
        self.register(late)
        full = make_fair(capacity=1)
        FairRegistration.objects.create(fair=full, job_seeker=make_jobseeker().jobseeker_profile)
        self.register(full)
        self.assertFalse(FairRegistration.objects.filter(job_seeker__user=self.seeker).exists())

    def test_cancel_before_fair_date(self):
        fair = make_fair()
        self.register(fair)
        registration = FairRegistration.objects.get()
        self.client.post(reverse("career_fairs:cancel_registration", args=[registration.id]))
        self.assertFalse(FairRegistration.objects.exists())


class EmployerParticipationTests(TestCase):
    def setUp(self):
        self.employer = make_employer()
        self.client.force_login(self.employer)
        self.fair = make_fair()

    def test_join_with_details_then_edit_and_withdraw(self):
        job = make_job(self.employer)
        response = self.client.post(reverse("career_fairs:join", args=[self.fair.id]), {
            "booth_purpose": "hiring", "roles_offered": "Developer", "required_skills": "Python",
            "field_of_study": "computing", "linked_vacancies": [job.id]})
        self.assertRedirects(response, reverse("career_fairs:employer_fairs"))
        participation = FairParticipation.objects.get()
        self.assertEqual(participation.status, ParticipationStatus.PENDING)
        self.assertEqual(list(participation.linked_vacancies.all()), [job])
        self.assertTrue(participation.is_complete)

        self.client.post(reverse("career_fairs:edit_participation", args=[participation.id]), {
            "booth_purpose": "internships", "roles_offered": "Intern", "required_skills": "Python, SQL",
            "field_of_study": "computing"})
        participation.refresh_from_db()
        self.assertEqual(participation.booth_purpose, "internships")
        self.client.post(reverse("career_fairs:withdraw", args=[participation.id]))
        self.assertFalse(FairParticipation.objects.exists())

    def test_cannot_link_another_employers_vacancy(self):
        other_job = make_job(make_employer(company_name="Other"))
        response = self.client.post(reverse("career_fairs:join", args=[self.fair.id]), {
            "booth_purpose": "hiring", "roles_offered": "Dev", "required_skills": "Python",
            "field_of_study": "computing", "linked_vacancies": [other_job.id]})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(FairParticipation.objects.exists())


class AdminFairTests(TestCase):
    def setUp(self):
        self.client.force_login(make_admin())

    def fair_data(self, **extra):
        today = timezone.localdate()
        data = {"name": "Spring Fair", "description": "Fair", "date": (today + timezone.timedelta(days=20)).isoformat(),
                "start_time": "09:00", "end_time": "17:00", "venue": "Hall", "virtual_link": "",
                "registration_deadline": (today + timezone.timedelta(days=10)).isoformat(), "capacity": ""}
        data.update(extra)
        return data

    def test_create_validate_publish_cancel(self):
        response = self.client.post(reverse("career_fairs:create_fair"), self.fair_data(
            registration_deadline=(timezone.localdate() + timezone.timedelta(days=30)).isoformat()))
        self.assertFalse(CareerFair.objects.exists())  # deadline after the fair date
        self.assertEqual(response.status_code, 200)
        self.client.post(reverse("career_fairs:create_fair"), self.fair_data())
        fair = CareerFair.objects.get()
        self.assertEqual(fair.status, FairStatus.DRAFT)
        self.client.post(reverse("career_fairs:publish_fair", args=[fair.id]))
        self.client.post(reverse("career_fairs:cancel_fair", args=[fair.id]))
        fair.refresh_from_db()
        self.assertEqual(fair.status, FairStatus.CANCELLED)

    def test_delete_only_without_registrations(self):
        fair = make_fair()
        FairRegistration.objects.create(fair=fair, job_seeker=make_jobseeker().jobseeker_profile)
        self.client.post(reverse("career_fairs:delete_fair", args=[fair.id]))
        self.assertTrue(CareerFair.objects.filter(id=fair.id).exists())

    def test_session_must_be_within_fair_time(self):
        fair = make_fair()
        url = reverse("career_fairs:add_session", args=[fair.id])
        data = {"title": "Talk", "session_type": "talk", "speaker": "", "location": "", "topics": "",
                "start_time": "08:00", "end_time": "09:30"}
        self.client.post(url, data)
        self.assertFalse(fair.sessions.exists())
        self.client.post(url, {**data, "start_time": "10:00", "end_time": "11:00"})
        self.assertEqual(fair.sessions.get().start_time, time(10))

    def test_approve_with_unique_booth(self):
        fair = make_fair()
        first = FairParticipation.objects.create(fair=fair, company=make_employer().company, booth_purpose="hiring")
        second = FairParticipation.objects.create(fair=fair, company=make_employer(company_name="B").company,
                                                  booth_purpose="showcase")
        self.client.post(reverse("career_fairs:decide", args=[first.id]), {"decision": "approved", "booth_number": "a1"})
        self.client.post(reverse("career_fairs:decide", args=[second.id]), {"decision": "approved", "booth_number": "A1"})
        first.refresh_from_db(), second.refresh_from_db()
        self.assertEqual((first.status, first.booth_number), (ParticipationStatus.APPROVED, "A1"))
        self.assertEqual(second.status, ParticipationStatus.PENDING)  # booth already taken
        self.assertContains(self.client.get(reverse("career_fairs:participants", args=[fair.id])), "Incomplete details")

    def test_registration_list_shows_total_and_job_seekers(self):
        fair = make_fair()
        FairRegistration.objects.create(fair=fair, job_seeker=make_jobseeker(email="reg@example.com").jobseeker_profile)
        response = self.client.get(reverse("career_fairs:registrations", args=[fair.id]))
        self.assertContains(response, "Total: 1")
        self.assertContains(response, "reg@example.com")

    def test_filter_fair_list(self):
        upcoming = make_fair()
        CareerFair.objects.filter(id=make_fair(status=FairStatus.DRAFT).id).update(name="Draft Fair")
        url = reverse("career_fairs:manage_fairs")
        self.assertEqual(list(self.client.get(url, {"status": "upcoming"}).context["fairs"]), [upcoming])
        self.assertEqual(len(self.client.get(url, {"q": "draft"}).context["fairs"]), 1)
        self.assertContains(self.client.get(url, {"status": "cancelled"}), "No career fair matches these filters.")

    def test_only_admin_can_manage(self):
        self.client.force_login(make_employer())
        self.assertEqual(self.client.get(reverse("career_fairs:manage_fairs")).status_code, 403)
