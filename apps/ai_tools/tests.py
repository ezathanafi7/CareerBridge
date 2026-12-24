"""Tests for Module 5 - AI Resume and Career Tools (F15 - F18). The offline provider is used, so no API key is needed."""
import io
import json
import urllib.error
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from apps.applications.services import submit_application
from apps.career_fairs.models import AgendaSession, FairParticipation, FairRegistration
from apps.core.testing import make_admin, make_employer, make_fair, make_job, make_jobseeker, pdf_upload
from apps.jobs.models import SavedJob

from .models import AIRequestLog, AISettings, FairPlan, FlagStatus, ResumeAnalysis, VerifiedResume
from .schemas import AIResponseError, clean_analysis
from .services.gemini import GeminiProvider
from .services.offline import OfflineProvider
from .services.providers import AIServiceError
from .services.verified_resume import (_remove_term, compare_lines, find_lost_lines, find_unsupported,
                                       group_repeated_places, restore_lost_lines)


class AnalysisTests(TestCase):
    def setUp(self):
        self.job = make_job(make_employer(), skills="Python, Django, Docker, Kubernetes")
        self.seeker = make_jobseeker()
        SavedJob.objects.create(job_seeker=self.seeker.jobseeker_profile, job=self.job)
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

    def test_only_saved_open_jobs_are_listed(self):
        employer = self.job.employer.user
        not_saved = make_job(employer, title="Not saved job")
        closed = make_job(employer, title="Hidden vacancy", is_hidden=True)
        SavedJob.objects.create(job_seeker=self.seeker.jobseeker_profile, job=closed)
        page = self.client.get(reverse("ai_tools:analyse"))
        self.assertContains(page, self.job.title)
        self.assertNotContains(page, "Not saved job")
        self.assertNotContains(page, "Hidden vacancy")
        self.analyse(job=not_saved.id)
        self.assertFalse(ResumeAnalysis.objects.exists())

    def test_vacancy_they_came_from_is_listed_and_chosen(self):
        other = make_job(self.job.employer.user, title="Not saved job")
        url = f"{reverse('ai_tools:analyse')}?job={other.id}"
        cards = self.client.get(url).context["cards"]
        self.assertEqual([(c["job"].id, c["chosen"]) for c in cards], [(other.id, True), (self.job.id, False)])
        self.client.post(url, {"job": other.id, "resume_choice": "profile"})
        self.assertEqual(ResumeAnalysis.objects.get().job, other)
        self.assertEqual(self.client.get(f"{reverse('ai_tools:analyse')}?job=abc").status_code, 200)

    def test_no_saved_jobs_shows_what_to_do(self):
        SavedJob.objects.all().delete()
        page = self.client.get(reverse("ai_tools:analyse"))
        self.assertContains(page, "Save a job first")
        self.assertContains(page, "How it works")
        self.assertNotContains(page, 'name="resume_choice"')

    def test_view_all_button_only_with_more_than_three_saved_jobs(self):
        url = reverse("ai_tools:analyse")
        self.assertNotContains(self.client.get(url), "View all saved jobs")
        for number in range(3):
            job = make_job(self.job.employer.user, title=f"Job {number}")
            SavedJob.objects.create(job_seeker=self.seeker.jobseeker_profile, job=job)
        page = self.client.get(url)
        self.assertContains(page, "View all saved jobs (4)")
        self.assertEqual(page.context["cards"][0]["job"].title, "Job 2")  # the latest saved comes first

    def test_last_score_is_shown(self):
        self.analyse()
        score = ResumeAnalysis.objects.get().overall_score
        self.assertContains(self.client.get(reverse("ai_tools:analyse")), f'Last score </span>{score}')
        self.assertContains(self.client.get(reverse("jobs:detail", args=[self.job.id])), "View last score")

    def test_vacancy_button_goes_straight_to_the_score(self):
        SavedJob.objects.all().delete()  # it works without saving the job
        url = reverse("ai_tools:analyse_job", args=[self.job.id])
        self.assertContains(self.client.get(reverse("jobs:detail", args=[self.job.id])), f'action="{url}"')
        response = self.client.post(url)
        self.assertRedirects(response, reverse("ai_tools:analysis_detail", args=[ResumeAnalysis.objects.get().id]))

    def test_vacancy_button_without_a_resume_opens_the_form(self):
        profile = self.seeker.jobseeker_profile
        profile.resumes.all().delete()
        form_url = f"{reverse('ai_tools:analyse')}?job={self.job.id}"
        self.assertContains(self.client.get(reverse("jobs:detail", args=[self.job.id])), f'href="{form_url}"')
        self.assertRedirects(self.client.post(reverse("ai_tools:analyse_job", args=[self.job.id])), form_url)

    def test_vacancy_button_when_the_ai_fails_or_the_job_is_closed(self):
        url = reverse("ai_tools:analyse_job", args=[self.job.id])
        with mock.patch.object(OfflineProvider, "analyse", side_effect=AIResponseError("bad")):
            response = self.client.post(url, follow=True)
        self.assertRedirects(response, reverse("jobs:detail", args=[self.job.id]))
        self.assertContains(response, "not available right now")
        self.job.is_hidden = True
        self.job.save()
        self.assertRedirects(self.client.post(url), reverse("jobs:list"))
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
        self.client.post(reverse("ai_tools:analyse_job", args=[self.job.id]))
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
        kinds = [row["kind"] for row in compare_lines(
            "Python\nBuilt web pages\nHobby: fishing", "Python\nBuilt fast web pages\nDocker")]
        self.assertEqual(kinds, ["same", "reworded", "added", "removed"])

    def test_comparison_of_a_two_column_resume(self):
        """The columns are read in another order, and short lines are joined: that is not "removed"."""
        rows = compare_lines("Arduino IDE\nXampp\n-\nAINA\nBINTI TEST", "CONTACT\nAina Binti Test\nSKILLS\nArduino IDE, Xampp")
        self.assertEqual([(row["kind"], row["old"]) for row in rows], [
            ("added", ""), ("reworded", "AINA\nBINTI TEST"), ("added", ""), ("reworded", "Arduino IDE\nXampp")])

    def test_editor_opens_on_its_own_tab_and_stays_there_after_saving(self):
        self.generate()
        verified = VerifiedResume.objects.get()
        url = reverse("ai_tools:verified_detail", args=[verified.id])
        page = self.client.get(url + "?tab=edit")
        self.assertContains(page, '<div class="tab-pane show active" id="edit"')
        self.assertNotContains(page, '<div class="tab-pane show active" id="compare"')
        edit_url = reverse("ai_tools:verified_edit", args=[verified.id])
        self.assertRedirects(self.client.post(edit_url, {"content": verified.content}), url + "?tab=edit")
        self.assertEqual(self.client.post(edit_url, {"content": ""}).context["tab"], "edit")  # error: still the editor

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
        response = self.client.post(reverse("ai_tools:analyse_job", args=[job.id]), follow=True)
        self.assertContains(response, "not available right now")
        self.client.force_login(make_admin())
        self.assertContains(self.client.get(reverse("administration:dashboard")), "Unavailable")


class ResumeQualityTests(TestCase):
    """Problems seen with a real Gemini rewrite: false flags, half-empty lines and lost layout."""

    def test_punctuation_lost_by_the_pdf_reader_is_not_flagged(self):
        source = "Python Essentials 1  Cisco Networking Academy 2024\nWrote C# services"
        term = "Python Essentials 1 - Cisco Networking Academy"
        self.assertEqual(find_unsupported(term, {"certifications": [term]}, source, ""), [])

    def test_invented_items_are_still_flagged(self):
        flags = find_unsupported("Python, Kubernetes, C++", {"skills": ["Kubernetes", "C++"]}, "Python and C#", "")
        self.assertEqual([item["text"] for item in flags], ["Kubernetes", "C++"])

    def test_removing_an_item_leaves_no_empty_date_line(self):
        content = "CERTIFICATIONS\nFake Certificate (2024)\nReal Certificate (2023)"
        self.assertEqual(_remove_term(content, "Fake Certificate"), "CERTIFICATIONS\nReal Certificate (2023)")

    def test_pdf_keeps_every_line_of_text(self):
        from apps.core.pdf import build_resume_pdf, extract_pdf_text, is_resume_heading

        text = ("CONTACT\nAina Test\naina@example.com\n\nEXPERIENCE\nDeveloper Intern | Jun 2025 - Aug 2025\n"
                "Example Sdn Bhd\n- Built <reports> & tests\n\nEDUCATION\nBachelor of IT\nCGPA 3.52 / 4.00")
        read_back = extract_pdf_text(io.BytesIO(build_resume_pdf("Resume", text)))
        for part in ("Aina Test", "aina@example.com", "Developer Intern", "Jun 2025 - Aug 2025", "Example Sdn Bhd",
                     "- Built <reports> & tests", "EDUCATION", "CGPA 3.52 / 4.00"):
            self.assertIn(part, read_back)
        self.assertFalse(is_resume_heading("CGPA 3.52 / 4.00"))

    def test_analysis_prompt_asks_for_percentages_without_the_weights(self):
        from .prompts import analysis_prompt

        prompt = analysis_prompt("Resume", {"title": "Dev", "skills": "Python", "description": "", "requirements": ""})
        self.assertIn("percentage from 0 to 100", prompt)
        self.assertNotIn("points)", prompt)

    def test_names_in_capitals_are_not_headings(self):
        from apps.core.pdf import is_resume_heading

        for line in ("SMK CONTOH INTAN", "POLITEKNIK CONTOH", "SIJIL PELAJARAN MALAYSIA", "AHMAD BIN SAMPEL"):
            self.assertFalse(is_resume_heading(line), line)
        for line in ("EDUCATION", "WORK EXPERIENCE", "SKILLS & EXPERTISE", "CO-CURRICULAR ACTIVITIES"):
            self.assertTrue(is_resume_heading(line), line)

    def test_same_school_is_written_once(self):
        content = ("ACTIVITIES\nCross country\nSMK A\n\nChess | 2020\nSMK A\n\nEDUCATION\nDiploma | 2023\nPoliteknik B\n\n"
                   "SPM | 2021\nSMK A")
        self.assertEqual(group_repeated_places(content),
                         "ACTIVITIES\nSMK A\n- Cross country\n- Chess (2020)\n\nEDUCATION\nDiploma | 2023\nPoliteknik B\n\n"
                         "SPM | 2021\nSMK A")

    def test_dated_entries_and_entries_with_bullets_are_not_grouped(self):
        content = ("EDUCATION\nDiploma | 2023\nPoliteknik B\n\nCertificate | 2020\nPoliteknik B\n\nCERTIFICATIONS\nA\n2024\nB\n2024")
        self.assertEqual(group_repeated_places(content), content)
        content = "ACTIVITIES\nLeader | 2024\nClub\n- Built A\n\nMember | 2025\nClub\n- Built B"
        self.assertEqual(group_repeated_places(content), content)

    def test_headings_are_accepted_in_any_letter_case(self):
        from apps.core.pdf import tidy_headings

        text = "Summary\nI like Education\n\neducation\nBachelor of IT\n**Work Experience:**\nIntern\n- Languages: Malay"
        self.assertEqual(tidy_headings(text), "SUMMARY\nI like Education\n\nEDUCATION\nBachelor of IT\nWORK EXPERIENCE\n"
                                              "Intern\n- Languages: Malay")

    def test_lost_line_is_found_even_if_its_words_are_used_elsewhere(self):
        content = ("SKILLS\nWeb systems\nPython\n\nPROJECTS\nCareerBridge\nBuilt a responsive page\n\nSUMMARY\nStudent\n"
                   "Good at MVC design\n\nCERTIFICATIONS\nPython Essentials 1 (2024)")
        original = "Python Essentials 1 (2024)\nResponsive Web Design - freeCodeCamp\nAvailable on request."
        self.assertEqual(find_lost_lines(original, content), ["Responsive Web Design - freeCodeCamp"])

    def test_lost_lines_are_found_but_reworded_lines_are_not(self):
        original = "STRENGTH\nExcellent communication skills\nDeveloping web systems\nCreative"
        self.assertEqual(find_lost_lines(original, "SKILLS\nDeveloped a web system"),
                         ["Excellent communication skills", "Creative"])

    @override_settings(AI_PROVIDER="offline")
    def test_lost_lines_are_put_back(self):
        empty = {"skills": [], "job_titles": [], "employers": [], "qualifications": [], "certifications": []}
        original = "SKILLS\nPython\nSTRENGTH\nExcellent communication"
        result = restore_lost_lines({"content": "SKILLS\nPython", "entities": empty}, original)
        self.assertIn("Excellent communication", result["content"])
        self.assertEqual(find_lost_lines(original, result["content"]), [])

    @override_settings(AI_PROVIDER="gemini", GEMINI_API_KEY="")
    def test_first_version_is_kept_if_the_second_request_fails(self):
        first = {"content": "SKILLS\nPython", "entities": {}}
        self.assertIs(restore_lost_lines(first, "Python\nExcellent communication"), first)


class GeminiRetryTests(TestCase):
    """No real request is sent: urlopen is replaced."""

    def send(self, *answers):
        with mock.patch("apps.ai_tools.services.gemini.time.sleep"), \
                mock.patch("apps.ai_tools.services.gemini.urllib.request.urlopen", side_effect=answers) as urlopen:
            try:
                result = GeminiProvider("test-key", "test-model").generate_json("Hello")
            except AIServiceError as error:
                result = str(error)
        return result, urlopen.call_count

    @staticmethod
    def http_error(code):
        return urllib.error.HTTPError("https://example.com", code, "error", {}, None)

    @staticmethod
    def reply(text):
        return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": text}]}}]}).encode())

    def test_busy_service_is_tried_again(self):
        self.assertEqual(self.send(self.http_error(503), self.reply('{"ok": 1}')), ({"ok": 1}, 2))

    def test_broken_reply_is_tried_again(self):
        self.assertEqual(self.send(self.reply("not json"), self.reply('{"ok": 1}')), ({"ok": 1}, 2))

    def test_stops_after_three_tries(self):
        self.assertEqual(self.send(*[self.http_error(503)] * 3), ("Gemini API returned HTTP 503.", 3))

    def test_wrong_key_and_free_limit_are_not_tried_again(self):
        for code in (400, 403, 429):
            self.assertEqual(self.send(self.http_error(code)), (f"Gemini API returned HTTP {code}.", 1))

    def test_dropped_connection_is_tried_again_but_a_timeout_is_not(self):
        self.assertEqual(self.send(urllib.error.URLError("reset"), self.reply('{"ok": 1}')), ({"ok": 1}, 2))
        self.assertEqual(self.send(TimeoutError("timed out"))[1], 1)
