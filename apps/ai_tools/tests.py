"""Tests for Module 5 - AI Resume and Career Tools (F15 - F18). The offline provider is used, so no API key is needed."""
import io
import json
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from apps.applications.services import submit_application
from apps.career_fairs.models import AgendaSession, FairParticipation, FairRegistration
from apps.core.testing import make_admin, make_employer, make_fair, make_job, make_jobseeker, pdf_upload

from .models import AIRequestLog, AISettings, FairPlan, FlagStatus, ResumeAnalysis, VerifiedResume
from .schemas import AIResponseError, clean_analysis
from .services.gemini import GeminiProvider
from .services.offline import OfflineProvider
from .services.verified_resume import compare_lines


class AnalysisTests(TestCase):
    def setUp(self):
        self.job = make_job(make_employer(), skills="Python, Django, Docker, Kubernetes")
        self.seeker = make_jobseeker()
        self.client.force_login(self.seeker)

    def analyse(self, **data):
        return self.client.post(reverse("ai_tools:analyse"), {"job": self.job.id, "resume_choice": "profile", **data})

    def test_analysis_is_saved_with_score_breakdown_and_keywords(self):
        response = self.analyse()
        analysis = ResumeAnalysis.objects.get()
        self.assertRedirects(response, reverse("ai_tools:analysis_detail", args=[analysis.id]))
        self.assertTrue(0 <= analysis.overall_score <= 100)
        self.assertEqual(set(analysis.breakdown), {"structure", "keywords", "clarity", "completeness"})
        self.assertEqual(analysis.matched_keywords, ["Python", "Django"])
        self.assertEqual(analysis.missing_keywords, ["Docker", "Kubernetes"])
        page = self.client.get(response.url)
        self.assertContains(page, "not</strong> an official ATS score")

    def test_scanned_pdf_without_text_is_refused(self):
        with mock.patch("apps.accounts.services.extract_pdf_text", return_value=""):
            response = self.analyse(resume_choice="upload", new_resume=pdf_upload())
        self.assertContains(response, "could not read any text")
        self.assertFalse(ResumeAnalysis.objects.exists())

    def test_hidden_vacancy_cannot_be_target(self):
        self.job.is_hidden = True
        self.job.save()
        self.analyse()
        self.assertFalse(ResumeAnalysis.objects.exists())

    def test_disabled_feature(self):
        AISettings.objects.update_or_create(pk=1, defaults={"analysis_enabled": False})
        self.assertContains(self.client.get(reverse("ai_tools:analyse")), "is turned off")

    def test_ai_failure_saves_nothing_and_is_logged(self):
        with mock.patch.object(OfflineProvider, "analyse", side_effect=AIResponseError("bad")):
            response = self.analyse()
        self.assertContains(response, "not available right now")
        self.assertFalse(ResumeAnalysis.objects.exists())
        self.assertFalse(AIRequestLog.objects.get().succeeded)


class VerifiedResumeTests(TestCase):
    def setUp(self):
        self.job = make_job(make_employer(), skills="Python, Django, Docker, Kubernetes")
        self.seeker = make_jobseeker()
        self.client.force_login(self.seeker)
        self.client.post(reverse("ai_tools:analyse"), {"job": self.job.id, "resume_choice": "profile"})
        self.analysis = ResumeAnalysis.objects.get()
        AISettings.objects.update_or_create(pk=1, defaults={"resume_threshold": 100})  # always offer it here

    def generate(self):
        return self.client.post(reverse("ai_tools:generate_verified", args=[self.analysis.id]))

    def test_offered_only_below_threshold(self):
        AISettings.objects.update_or_create(pk=1, defaults={"resume_threshold": 0})
        self.generate()
        self.assertFalse(VerifiedResume.objects.exists())

    def test_added_items_are_flagged_and_block_download(self):
        def fake_rewrite(provider, text, profile, job, missing):
            return {"content": "SKILLS\nPython, Django, Kubernetes\nEXPERIENCE\n- Senior Engineer at Google",
                    "entities": {"skills": ["Python", "Kubernetes"], "job_titles": ["Senior Engineer"],
                                 "employers": ["Google"], "qualifications": [], "certifications": []}}

        with mock.patch.object(OfflineProvider, "rewrite", fake_rewrite):
            self.generate()
        verified = VerifiedResume.objects.get()
        self.assertEqual(verified.version, 1)
        self.assertEqual(verified.original_resume, self.seeker.jobseeker_profile.profile_resume)
        flagged = {item["text"] for item in verified.flagged_items}
        self.assertEqual(flagged, {"Kubernetes", "Senior Engineer", "Google"})

        download = reverse("ai_tools:verified_download", args=[verified.id])
        self.assertRedirects(self.client.get(download), reverse("ai_tools:verified_detail", args=[verified.id]))

        ids = {item["text"]: item["id"] for item in verified.flagged_items}
        flag_url = lambda name: reverse("ai_tools:verified_flag", args=[verified.id, ids[name]])  # noqa: E731
        self.client.post(flag_url("Kubernetes"), {"action": "remove"})
        self.client.post(flag_url("Google"), {"action": "remove"})
        self.client.post(flag_url("Senior Engineer"), {"action": "confirm"})
        verified.refresh_from_db()
        self.assertNotIn("Kubernetes", verified.content)
        self.assertIn("Python, Django", verified.content)
        self.assertTrue(verified.can_download)
        response = self.client.get(download)
        self.assertEqual(response["Content-Type"], "application/pdf")

    def test_edit_rescore_and_new_flag_from_edit(self):
        self.generate()
        verified = VerifiedResume.objects.get()
        self.client.post(reverse("ai_tools:verified_edit", args=[verified.id]),
                         {"content": verified.content + "\nDocker"})
        verified.refresh_from_db()
        self.assertEqual([i["text"] for i in verified.flagged_items if i["status"] == FlagStatus.PENDING], ["Docker"])
        self.client.post(reverse("ai_tools:verified_rescore", args=[verified.id]))
        verified.refresh_from_db()
        self.assertIsNotNone(verified.new_score)

    def test_comparison_marks_changes(self):
        kinds = [row["kind"] for row in compare_lines("A\nB\nC", "A\nB2\nC\nD")]
        self.assertEqual(kinds, ["same", "reworded", "same", "added"])

    def test_other_users_cannot_open(self):
        self.generate()
        self.client.force_login(make_jobseeker())
        response = self.client.get(reverse("ai_tools:verified_detail", args=[VerifiedResume.objects.get().id]))
        self.assertEqual(response.status_code, 404)


class RecommendationTests(TestCase):
    def setUp(self):
        employer = make_employer()
        self.good = make_job(employer, title="Django Dev", skills="Python, Django")
        self.weak = make_job(employer, title="Data", skills="Python, Tableau, R")
        self.applied = make_job(employer, title="Applied", skills="Python")
        make_job(employer, title="Hidden", skills="Python, Django", is_hidden=True)
        self.seeker = make_jobseeker()
        profile = self.seeker.jobseeker_profile
        submit_application(self.applied, profile, profile.profile_resume)
        self.client.force_login(self.seeker)

    def test_ranked_and_filtered(self):
        results = self.client.post(reverse("ai_tools:recommended_jobs")).context["results"]
        titles = [r["job"].title for r in results]
        self.assertEqual(titles[0], "Django Dev")
        self.assertNotIn("Applied", titles)
        self.assertNotIn("Hidden", titles)
        self.assertEqual([r["score"] for r in results], sorted((r["score"] for r in results), reverse=True))
        self.assertTrue(all(r["reason"] for r in results))

    def test_needs_skills_or_resume(self):
        self.client.force_login(make_jobseeker(skills="", with_resume=False))
        self.assertContains(self.client.post(reverse("ai_tools:recommended_jobs")), "Complete my profile")

    def test_find_jobs_teaser_uses_the_latest_results(self):
        jobs_page = reverse("jobs:list")
        self.assertContains(self.client.get(jobs_page), "Find jobs for me")  # not asked yet
        self.client.post(reverse("ai_tools:recommended_jobs"))
        response = self.client.get(jobs_page)
        self.assertEqual(response.context["teaser"]["results"][0]["job"].title, "Django Dev")
        self.assertContains(response, "All vacancies")
        self.assertIsNone(self.client.get(jobs_page, {"q": "python"}).context["teaser"])  # hidden while searching
        again = self.client.get(reverse("ai_tools:recommended_jobs"))  # opened from the teaser: no new AI call
        self.assertEqual(again.context["results"][0]["job"].title, "Django Dev")


class FairPrepTests(TestCase):
    def setUp(self):
        self.fair = make_fair()
        employer = make_employer()
        participation = FairParticipation.objects.create(
            fair=self.fair, company=employer.company, booth_purpose="hiring", roles_offered="Dev",
            required_skills="Python, Docker", field_of_study="computing", status="approved", booth_number="B2")
        participation.linked_vacancies.add(make_job(employer, skills="Kubernetes", is_hidden=True))
        FairParticipation.objects.create(fair=self.fair, company=make_employer(company_name="Pending").company,
                                         booth_purpose="hiring", status="pending")
        AgendaSession.objects.create(fair=self.fair, title="Docker workshop", session_type="workshop",
                                     start_time="09:00", end_time="10:00", topics="Docker")
        self.seeker = make_jobseeker()
        self.registration = FairRegistration.objects.create(fair=self.fair, job_seeker=self.seeker.jobseeker_profile)
        self.client.force_login(self.seeker)
        self.url = reverse("ai_tools:fair_prep", args=[self.registration.id])

    def test_plan_ranks_approved_employers_and_avoids_clashes(self):
        self.client.post(self.url, {"goals": ["job", "learn"]})
        plan = FairPlan.objects.get().plan
        self.assertEqual([e["company"] for e in plan["employers"]], ["Acme Sdn Bhd"])
        employer = plan["employers"][0]
        self.assertEqual(employer["booth_number"], "B2")
        self.assertIn("Docker", employer["skill_gaps"])
        self.assertNotIn("Kubernetes", employer["skill_gaps"])  # from a hidden vacancy
        self.assertEqual([s["title"] for s in plan["sessions"]], ["Docker workshop"])
        booth = next(item for item in plan["schedule"] if item["kind"] == "booth")
        self.assertEqual(booth["start"], "10:00")  # after the 09:00-10:00 session
        self.assertContains(self.client.get(self.url), "guidance only")

    def test_goal_required_and_only_own_registration(self):
        self.client.post(self.url, {})
        self.assertFalse(FairPlan.objects.exists())
        self.client.force_login(make_jobseeker())
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_outdated_plan_message(self):
        self.client.post(self.url, {"goals": ["network"]})
        self.fair.description = "Changed"
        self.fair.save()
        self.assertContains(self.client.get(self.url), "fair details have changed")


class GeminiProviderTests(TestCase):
    def reply(self, payload):
        body = json.dumps({"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]}).encode()
        return mock.MagicMock(__enter__=lambda s: io.BytesIO(body), __exit__=lambda *a: False)

    def test_parses_and_checks_reply(self):
        payload = {"breakdown": {k: {"score": 80, "explanation": "ok"} for k in
                                 ("structure", "keywords", "clarity", "completeness")},
                   "matched_keywords": ["Python"], "missing_keywords": [], "recommendations": ["Add numbers"]}
        provider = GeminiProvider(api_key="test-key", model="gemini-test")
        with mock.patch("urllib.request.urlopen", return_value=self.reply(payload)) as urlopen:
            result = provider.analyse("resume", {"title": "Dev", "skills": "Python", "description": "", "requirements": ""})
        self.assertEqual(result["overall_score"], 80)
        request = urlopen.call_args[0][0]
        self.assertEqual(request.get_header("X-goog-api-key"), "test-key")  # key in a header, not the URL
        self.assertNotIn("test-key", request.full_url)

    def test_bad_shape_rejected(self):
        with self.assertRaises(AIResponseError):
            clean_analysis({"breakdown": {"structure": {"score": "high"}}})

    @override_settings(AI_PROVIDER="gemini", GEMINI_API_KEY="")
    def test_missing_key_shows_friendly_error(self):
        seeker = make_jobseeker()
        self.client.force_login(seeker)
        job = make_job(make_employer())
        response = self.client.post(reverse("ai_tools:analyse"), {"job": job.id, "resume_choice": "profile"})
        self.assertContains(response, "not available right now")
        self.client.force_login(make_admin())
        self.assertContains(self.client.get(reverse("administration:dashboard")), "Unavailable")
