"""Tests for Module 2 - Job Recruitment (F06 - F08)."""
from django.urls import reverse
from django.test import TestCase
from django.utils import timezone

from apps.applications.models import Application, ApplicationStatus
from apps.applications.services import submit_application
from apps.core.testing import make_employer, make_job, make_jobseeker, pdf_upload

from .models import JobPosting, JobStatus


class SearchJobsTests(TestCase):
    def setUp(self):
        self.employer = make_employer()
        self.open_job = make_job(self.employer, title="Python Developer")
        make_job(self.employer, title="Draft Job", status=JobStatus.DRAFT)
        make_job(self.employer, title="Closed Job", status=JobStatus.CLOSED)
        make_job(self.employer, title="Hidden Job", is_hidden=True, hidden_reason="Spam")
        expired = make_job(self.employer, title="Expired Job")
        JobPosting.objects.filter(id=expired.id).update(closing_date=timezone.localdate() - timezone.timedelta(days=1))

    def test_list_shows_only_open_vacancies(self):
        response = self.client.get(reverse("jobs:list"))
        self.assertEqual([job.title for job in response.context["page_obj"]], ["Python Developer"])

    def test_keyword_and_filters(self):
        make_job(self.employer, title="Accountant", skills="Excel", location="Penang", job_type="internship")
        response = self.client.get(reverse("jobs:list"), {"q": "excel"})
        self.assertEqual([j.title for j in response.context["page_obj"]], ["Accountant"])
        response = self.client.get(reverse("jobs:list"), {"location": "penang", "job_type": "internship"})
        self.assertEqual(len(response.context["page_obj"]), 1)
        response = self.client.get(reverse("jobs:list"), {"q": "zzz"})
        self.assertContains(response, "No vacancy matches your search")

    def test_salary_range_and_sort(self):
        make_job(self.employer, title="Intern", salary_min=1200, salary_max=1500)
        make_job(self.employer, title="Junior", salary_min=2800, salary_max=3300)
        make_job(self.employer, title="Senior", salary_min=5000, salary_max=7000)
        titles = lambda **query: [j.title for j in self.client.get(reverse("jobs:list"), query).context["page_obj"]]
        self.assertEqual(titles(salary="below_2000"), ["Intern"])
        self.assertEqual(titles(salary="3000_4999"), ["Junior"])  # 2,800 - 3,300 overlaps the band
        self.assertEqual(titles(salary="5000_up"), ["Senior"])
        # jobs with no salary (Python Developer) go last in both salary sorts
        self.assertEqual(titles(sort="salary_high"), ["Senior", "Junior", "Intern", "Python Developer"])
        self.assertEqual(titles(sort="salary_low"), ["Intern", "Junior", "Senior", "Python Developer"])

    def test_more_options_panel_opens_when_used(self):
        url = reverse("jobs:list")
        self.assertNotContains(self.client.get(url), 'class="collapse show"')
        self.assertContains(self.client.get(url, {"q": "python"}), "More options")
        self.assertNotContains(self.client.get(url, {"q": "python"}), 'class="collapse show"')
        self.assertContains(self.client.get(url, {"salary": "below_2000"}), 'class="collapse show"')
        self.assertContains(self.client.get(url, {"sort": "salary_high"}), 'class="collapse show"')

    def test_applicant_can_still_open_a_closed_job(self):
        seeker = make_jobseeker()
        submit_application(self.open_job, seeker.jobseeker_profile, seeker.jobseeker_profile.profile_resume)
        self.open_job.status = JobStatus.CLOSED
        self.open_job.save()
        self.client.force_login(seeker)
        response = self.client.get(reverse("jobs:detail", args=[self.open_job.id]))
        self.assertContains(response, "not accepting applications")
        self.client.force_login(make_jobseeker(email="other@example.com"))
        self.assertEqual(self.client.get(reverse("jobs:detail", args=[self.open_job.id])).status_code, 404)

    def test_unpublished_job_detail_is_404_for_public(self):
        draft = JobPosting.objects.get(title="Draft Job")
        self.assertEqual(self.client.get(reverse("jobs:detail", args=[draft.id])).status_code, 404)
        self.client.force_login(self.employer)  # the owner can still see it
        self.assertEqual(self.client.get(reverse("jobs:detail", args=[draft.id])).status_code, 200)


class CompanyPagesTests(TestCase):
    def setUp(self):
        self.employer = make_employer(company_name="Acme Sdn Bhd")
        self.job = make_job(self.employer, title="Python Developer")
        make_job(self.employer, title="Old Draft", status=JobStatus.DRAFT)

    def test_list_and_detail(self):
        hidden = make_employer(email="off@example.com", company_name="Gone Ltd")
        hidden.is_active = False
        hidden.save()
        companies = self.client.get(reverse("jobs:companies")).context["page_obj"]
        self.assertEqual([(c.company_name, c.num_open_jobs) for c in companies], [("Acme Sdn Bhd", 1)])
        response = self.client.get(reverse("jobs:company", args=[self.employer.company.id]))
        self.assertEqual([j.title for j in response.context["jobs"]], ["Python Developer"])  # no drafts

    def test_incomplete_profile_has_no_page(self):
        self.employer.company.description = ""
        self.employer.company.save()
        self.assertEqual(self.client.get(reverse("jobs:company", args=[self.employer.company.id])).status_code, 404)

    def test_company_name_links_from_job_pages(self):
        url = reverse("jobs:company", args=[self.employer.company.id])
        self.assertContains(self.client.get(reverse("jobs:list")), url)
        self.assertContains(self.client.get(reverse("jobs:detail", args=[self.job.id])), url)


class ApplyTests(TestCase):
    def setUp(self):
        self.job = make_job(make_employer())
        self.seeker = make_jobseeker()
        self.client.force_login(self.seeker)
        self.url = reverse("jobs:apply", args=[self.job.id])

    def test_apply_with_profile_resume(self):
        response = self.client.post(self.url, {"resume_choice": "profile", "cover_note": "Hello"})
        self.assertRedirects(response, reverse("applications:my_applications"))
        application = Application.objects.get()
        self.assertEqual(application.status, ApplicationStatus.PENDING)
        self.assertEqual(application.history.count(), 1)

    def test_apply_with_new_pdf_keeps_profile_resume(self):
        profile = self.seeker.jobseeker_profile
        old = profile.profile_resume
        self.client.post(self.url, {"resume_choice": "upload", "new_resume": pdf_upload(name="other.pdf")})
        self.assertEqual(Application.objects.get().resume.original_name, "other.pdf")
        self.assertEqual(profile.profile_resume, old)

    def test_upload_choice_needs_a_file(self):
        response = self.client.post(self.url, {"resume_choice": "upload"})
        self.assertContains(response, "Choose a PDF file to upload.")

    def test_duplicate_application_blocked(self):
        self.client.post(self.url, {"resume_choice": "profile"})
        self.client.post(self.url, {"resume_choice": "profile"})
        self.assertEqual(Application.objects.count(), 1)

    def test_cannot_apply_to_closed_or_hidden(self):
        for change in ({"status": JobStatus.CLOSED}, {"status": JobStatus.PUBLISHED, "is_hidden": True}):
            JobPosting.objects.filter(id=self.job.id).update(**change)
            self.client.post(self.url, {"resume_choice": "profile"})
        self.assertFalse(Application.objects.exists())


class ManagePostingsTests(TestCase):
    def setUp(self):
        self.employer = make_employer()
        self.client.force_login(self.employer)

    def data(self, **extra):
        data = {"title": "QA Engineer", "description": "Test things", "requirements": "", "skills_required": "Selenium",
                "field_of_study": "computing", "job_type": "full_time", "location": "KL", "salary_min": "",
                "salary_max": "", "closing_date": (timezone.localdate() + timezone.timedelta(days=10)).isoformat(),
                "status": "published"}
        data.update(extra)
        return data

    def test_create_and_publish(self):
        response = self.client.post(reverse("jobs:create"), self.data())
        self.assertRedirects(response, reverse("jobs:my_postings"))
        job = JobPosting.objects.get()
        self.assertTrue(job.is_open)
        self.assertIsNotNone(job.published_at)

    def test_validation(self):
        response = self.client.post(reverse("jobs:create"), self.data(
            title="", closing_date="2000-01-01", salary_min="5000", salary_max="1000"))
        form = response.context["form"]
        self.assertIn("title", form.errors)
        self.assertIn("closing_date", form.errors)
        self.assertFalse(JobPosting.objects.exists())

    def test_incomplete_company_cannot_post(self):
        company = self.employer.company
        company.description = ""
        company.save()
        self.assertRedirects(self.client.get(reverse("jobs:create")), reverse("accounts:company"))

    def test_only_owner_can_edit_close_delete(self):
        other_job = make_job(make_employer(company_name="Other"))
        self.assertEqual(self.client.get(reverse("jobs:edit", args=[other_job.id])).status_code, 404)
        self.assertEqual(self.client.post(reverse("jobs:close", args=[other_job.id])).status_code, 404)

    def test_close_and_delete_rules(self):
        job = make_job(self.employer)
        self.client.post(reverse("jobs:close", args=[job.id]))
        job.refresh_from_db()
        self.assertEqual(job.status, JobStatus.CLOSED)

        job_with_application = make_job(self.employer, title="Popular")
        seeker = make_jobseeker()
        Application.objects.create(job=job_with_application, applicant=seeker.jobseeker_profile,
                                   resume=seeker.jobseeker_profile.profile_resume)
        self.client.post(reverse("jobs:delete", args=[job_with_application.id]))
        self.assertTrue(JobPosting.objects.filter(id=job_with_application.id).exists())
        self.client.post(reverse("jobs:delete", args=[job.id]))
        self.assertFalse(JobPosting.objects.filter(id=job.id).exists())

    def test_hidden_reason_shown_to_employer(self):
        make_job(self.employer, is_hidden=True, hidden_reason="Misleading salary")
        self.assertContains(self.client.get(reverse("jobs:my_postings")), "Misleading salary")
