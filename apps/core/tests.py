"""Tests for the shared pieces in apps.core."""
from datetime import timedelta

from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.ai_tools.models import ResumeAnalysis, VerifiedResume
from apps.applications.models import Application, ApplicationStatusHistory
from apps.applications.services import submit_application
from apps.career_fairs.models import FairParticipation, FairRegistration
from apps.core.testing import make_employer, make_fair, make_job, make_jobseeker
from apps.jobs.models import SavedJob

from .skills import clean_skills_text, mentioned_in, skill_overlap, spelling_suggestions, without_typos


class SkillsTests(TestCase):
    def test_clean_and_compare(self):
        self.assertEqual(clean_skills_text("Python,  django , python,JS"), ["Python", "django", "JS"])
        result = skill_overlap("Python, JavaScript, SQL", "python, js")
        self.assertEqual((result["score"], result["missing"]), (67, ["sql"]))

    def test_mentioned_in_uses_whole_words_and_aliases(self):
        self.assertTrue(mentioned_in("Built apps in React.js and Node", "React"))
        self.assertTrue(mentioned_in("Wrote C# services", "C#"))
        self.assertFalse(mentioned_in("Javanese culture club", "Java"))


class PagesTests(TestCase):
    def test_home_and_role_dashboards(self):
        self.assertEqual(self.client.get(reverse("core:home")).status_code, 200)
        self.client.force_login(make_jobseeker())
        self.assertTemplateUsed(self.client.get(reverse("core:dashboard")), "core/dashboard_jobseeker.html")
        self.client.force_login(make_employer())
        self.assertTemplateUsed(self.client.get(reverse("core:dashboard")), "core/dashboard_employer.html")


class SkillSpellingTests(SimpleTestCase):
    """Typing mistakes in skills (apps/core/skills.py)."""

    def test_typos_match_the_skill_they_mean(self):
        match = skill_overlap("python, dajngo, REST API, PostgreSQL, Docker", "Python, Django")
        self.assertEqual((match["score"], match["matched"]), (40, ["django", "python"]))
        self.assertEqual(skill_overlap("Django", "dajngo")["score"], 100)
        self.assertTrue(mentioned_in("Built sites with Django", "dajngo"))

    def test_different_skills_are_never_mixed_up(self):
        for one, other in [("Preact", "React"), ("Nest.js", "Next.js"), ("GitLab", "GitHub"), ("Java", "JavaScript"),
                           ("Looker", "Docker"), ("C", "C++"), ("UI Design", "UX Design")]:
            self.assertEqual(skill_overlap(one, other)["score"], 0, (one, other))

    def test_suggestions(self):
        self.assertEqual(spelling_suggestions("dajngo, Welding, GitLab, MyOwnTool, REST APIs, postgresql"),
                         [{"from": "dajngo", "to": ["Django"], "reason": "Spelling"}])
        self.assertEqual(spelling_suggestions("postgresql", capitals=True)[0]["to"], ["PostgreSQL"])

    def test_prompts_use_the_corrected_name_and_other_words_stay(self):
        self.assertEqual(without_typos("dajngo, MyOwnTool"), "Django, MyOwnTool")


class JobSeekerDashboardTests(TestCase):
    """Next steps and boxes of the job seeker dashboard (apps/core/jobseeker_dashboard.py)."""

    def setUp(self):
        self.seeker = make_jobseeker()
        self.profile = self.seeker.jobseeker_profile
        self.client.force_login(self.seeker)

    def page(self):
        return self.client.get(reverse("core:dashboard"))

    def steps(self):
        return [step["title"] for step in self.page().context["steps"]]

    def analysis(self, score, **extra):
        return ResumeAnalysis.objects.create(
            job_seeker=self.profile, job_title="Backend Developer", resume_text="x", overall_score=score, provider="offline",
            breakdown={"structure": {"score": 80, "explanation": ""}}, **extra)

    def test_new_account_and_resume_steps(self):
        self.assertEqual(self.steps(), ["Check your resume"])
        analysis = self.analysis(55)
        self.assertEqual(self.steps(), ["Improve your resume"])
        version = VerifiedResume.objects.create(job_seeker=self.profile, analysis=analysis, original_text="x", content="x",
                                                provider="offline", new_score=82, flagged_items=[{"id": 1, "status": "pending"}])
        self.assertEqual(self.steps(), ["Finish your improved resume"])
        self.assertContains(self.page(), "82 after AI improvement")
        version.flagged_items = []
        version.save()
        self.assertEqual(self.steps(), [])

    def test_most_urgent_steps_come_first(self):
        job = make_job(make_employer(), title="Interview job")
        application = submit_application(job, self.profile, self.profile.profile_resume)
        application.status = "shortlisted"
        application.save()
        tomorrow = timezone.localdate() + timedelta(days=1)
        ApplicationStatusHistory.objects.create(application=application, new_status="shortlisted", interview_date=tomorrow)
        closing = make_job(make_employer(), title="Closing job")
        closing.closing_date = tomorrow
        closing.save()
        SavedJob.objects.create(job_seeker=self.profile, job=closing)
        FairRegistration.objects.create(fair=make_fair(), job_seeker=self.profile)
        self.assertEqual(self.steps()[:3], ["Interview tomorrow", "Saved job closes tomorrow", "Plan your career fair"])
        self.assertContains(self.page(), "1 application in progress. Your next career fair is in")

    def test_many_interviews_messages_and_closing_jobs_are_grouped(self):
        employer, today = make_employer(), timezone.localdate()
        for number in range(4):
            job = make_job(employer, title=f"Interview {number}")
            application = submit_application(job, self.profile, self.profile.profile_resume)
            Application.objects.filter(id=application.id).update(status="shortlisted")
            ApplicationStatusHistory.objects.create(application=application, new_status="shortlisted",
                                                    interview_date=today + timedelta(days=9 - number))
        for number in range(3):
            application = submit_application(make_job(employer, title=f"Message {number}"), self.profile, self.profile.profile_resume)
            ApplicationStatusHistory.objects.create(application=application, new_status="pending", message="Hello")
            SavedJob.objects.create(job_seeker=self.profile, job=make_job(employer, title=f"Saved {number}", days=number + 2))
        FairRegistration.objects.create(fair=make_fair(), job_seeker=self.profile)
        self.assertEqual(self.steps(), ["4 interviews coming up", "3 new messages from employers", "3 saved jobs close soon",
                                        "Plan your career fair", "Check your resume"])
        page = self.page()
        self.assertIn("First in 6 days: Interview 3", page.context["steps"][0]["text"])
        self.assertContains(page, "Show 2 more")

    def test_recommendations_start_by_themselves(self):
        make_job(make_employer(), title="Django Dev", skills="Python, Django")
        self.assertContains(self.page(), "data-rec-update")
        self.client.post(reverse("ai_tools:recommended_jobs_update"))
        page = self.page()
        self.assertContains(page, "Django Dev")
        self.assertNotContains(page, "data-rec-update")


class EmployerNextStepsTests(TestCase):
    """The "What to do next" cards of the employer dashboard (apps/core/employer_dashboard.py)."""

    def setUp(self):
        self.employer = make_employer()
        self.client.force_login(self.employer)

    def steps(self):
        return [(s["title"], s["text"]) for s in self.client.get(reverse("core:dashboard")).context["steps"]]

    def titles(self):
        return [title for title, _ in self.steps()]

    def test_first_vacancy_and_company_profile(self):
        self.assertEqual(self.titles(), ["Post your first vacancy"])
        self.employer.company.description = ""
        self.employer.company.save()
        self.assertEqual(self.titles(), ["Complete your company profile"])

    def test_interview_applicants_and_closing_vacancy(self):
        job = make_job(self.employer, title="QA Trainee")
        self.assertEqual(self.titles(), [])
        today = timezone.localdate()
        first, second = (submit_application(job, user.jobseeker_profile, user.jobseeker_profile.profile_resume)
                         for user in (make_jobseeker(), make_jobseeker()))
        self.assertEqual(self.steps(), [("2 applicants to review", "Received today")])
        Application.objects.filter(id=second.id).update(submitted_at=timezone.now() - timedelta(days=4))
        first.status = "shortlisted"
        first.save()
        for days in (1, 2):  # moved to a day later: only the new date counts
            ApplicationStatusHistory.objects.create(application=first, new_status="shortlisted",
                                                    interview_date=today + timedelta(days=days))
        job.closing_date = today + timedelta(days=2)
        job.save()
        titles = self.titles()
        self.assertEqual(titles, ["Interview in 2 days", "1 applicant to review", "Vacancy closes in 2 days"])
        self.assertIn(("1 applicant to review", "Waiting for up to 4 days"), self.steps())
        make_job(self.employer, title="Second", days=5)
        self.assertEqual(self.steps()[2], ("2 vacancies close soon", "QA Trainee is first, in 2 days"))

    def test_many_interviews_are_one_card(self):
        job = make_job(self.employer)
        for days in (0, 1, 3, 8):
            seeker = make_jobseeker().jobseeker_profile
            application = submit_application(job, seeker, seeker.profile_resume)
            Application.objects.filter(id=application.id).update(status="shortlisted")
            ApplicationStatusHistory.objects.create(application=application, new_status="shortlisted",
                                                    interview_date=timezone.localdate() + timedelta(days=days))
        self.assertEqual(self.titles(), ["3 interviews in the next 3 days"])  # the one in 8 days can wait

    def test_other_companies_are_not_counted(self):
        make_job(self.employer)
        other = make_job(make_employer(), title="Other")
        seeker = make_jobseeker().jobseeker_profile
        submit_application(other, seeker, seeker.profile_resume)
        self.assertEqual(self.titles(), [])

    def test_unfinished_fair_details(self):
        make_job(self.employer)
        FairParticipation.objects.create(fair=make_fair(), company=self.employer.company, booth_purpose="hiring")
        self.assertEqual(self.titles(), ["Complete your fair details"])
        FairParticipation.objects.create(fair=make_fair(days=30), company=self.employer.company, booth_purpose="hiring")
        self.assertEqual(self.titles(), ["Complete your details for 2 fairs"])

    def test_draft_vacancies(self):
        make_job(self.employer, status="draft")
        self.assertEqual(self.titles(), ["Publish your draft vacancy"])
        make_job(self.employer, status="draft")
        self.assertEqual(self.titles(), ["2 draft vacancies"])
        url = self.client.get(reverse("core:dashboard")).context["steps"][0]["url"]
        self.assertEqual(len(self.client.get(url).context["page_obj"]), 2)
