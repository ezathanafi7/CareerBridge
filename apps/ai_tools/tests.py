"""Tests for Module 5 - AI Resume and Career Tools (F15 - F18). The offline provider is used, so no API key is needed."""
import io
import json
import urllib.error
from datetime import timedelta
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.applications.services import submit_application
from apps.career_fairs.models import AgendaSession, CareerFair, FairParticipation, FairRegistration
from apps.core.testing import make_admin, make_employer, make_fair, make_job, make_jobseeker, pdf_upload
from apps.jobs.models import SavedJob

from .models import AIRequestLog, AISettings, FairPlan, FlagStatus, JobRecommendation, ResumeAnalysis, VerifiedResume
from .schemas import AIResponseError, clean_analysis, clean_fair_labels, clean_skill_check, clean_skill_import
from .services import fair_rules
from .services.gemini import GeminiProvider
from .services.offline import OfflineProvider
from .services.providers import AIServiceError
from .services.recommendations import candidate_payload, claim_update, without_contact_details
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
        results = self.client.post(reverse("ai_tools:recommended_jobs")).context["saved"]["results"]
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
        self.assertContains(self.client.get(jobs_page), 'data-state="due"')  # the page starts the first one itself
        self.client.post(reverse("ai_tools:recommended_jobs"))
        response = self.client.get(jobs_page)
        self.assertEqual(response.context["teaser"]["saved"]["results"][0]["job"].title, "Django Dev")
        self.assertContains(response, "All vacancies")
        self.assertIsNone(self.client.get(jobs_page, {"q": "python"}).context["teaser"])  # hidden while searching
        again = self.client.get(reverse("ai_tools:recommended_jobs"))  # opened from the teaser: no new AI call
        self.assertEqual(again.context["saved"]["results"][0]["job"].title, "Django Dev")

    def teaser(self):
        return self.client.get(reverse("jobs:list")).context["teaser"]["saved"]

    def state(self):
        return self.client.get(reverse("jobs:list")).context["teaser"]["update_state"]

    def test_results_are_still_there_after_logging_in_again(self):
        self.client.post(reverse("ai_tools:recommended_jobs"))
        self.client.logout()
        self.client.force_login(self.seeker)
        self.assertEqual(self.teaser()["results"][0]["job"].title, "Django Dev")
        self.assertEqual(self.state(), "")
        self.client.force_login(make_jobseeker())
        self.assertIsNone(self.teaser())  # another job seeker does not see them

    def test_updates_by_itself_only_when_something_changed(self):
        update = reverse("ai_tools:recommended_jobs_update")
        with mock.patch.object(OfflineProvider, "rank_jobs", autospec=True, side_effect=OfflineProvider.rank_jobs) as ask:
            self.assertContains(self.client.get(reverse("core:dashboard")), "data-rec-update")
            self.assertEqual(self.client.post(update).json(), {"updated": True})  # the first time needs no click
            self.assertEqual(self.client.post(update).json(), {"updated": False, "waiting": False})  # nothing changed
            self.assertNotContains(self.client.get(reverse("core:dashboard")), "data-rec-update")
            self.assertEqual(ask.call_count, 1)
            make_job(self.good.employer.user, title="New job", skills="Python")
            self.assertContains(self.client.get(reverse("jobs:list")), "data-rec-update")
            self.assertEqual(self.client.post(update).json(), {"updated": True})
            self.assertIn("New job", [r["job"].title for r in self.teaser()["results"]])
            profile = self.seeker.jobseeker_profile
            profile.skills = "Python, Tableau, R"
            profile.save()
            self.assertEqual(self.client.post(update).json(), {"updated": True})
            self.assertEqual(ask.call_count, 3)

    def test_failed_update_keeps_the_old_results_and_waits(self):
        self.client.post(reverse("ai_tools:recommended_jobs"))
        make_job(self.good.employer.user, title="New job", skills="Python")
        with mock.patch.object(OfflineProvider, "rank_jobs", side_effect=AIResponseError("bad")):
            self.assertEqual(self.client.post(reverse("ai_tools:recommended_jobs_update")).json(), {"updated": False})
            self.assertContains(self.client.post(reverse("ai_tools:recommended_jobs")), "Django Dev")
        self.assertEqual(self.teaser()["results"][0]["job"].title, "Django Dev")
        self.assertEqual(self.state(), "")  # tried a moment ago

    def test_first_update_that_fails_leaves_the_button(self):
        with mock.patch.object(OfflineProvider, "rank_jobs", side_effect=AIServiceError("busy")):
            self.assertEqual(self.client.post(reverse("ai_tools:recommended_jobs_update")).json(), {"updated": False})
        page = self.client.get(reverse("jobs:list"))
        self.assertContains(page, "Find jobs for me")
        self.assertNotContains(page, "data-rec-update")

    def test_second_page_waits_instead_of_asking_twice(self):
        profile = self.seeker.jobseeker_profile
        self.assertTrue(claim_update(profile))
        self.assertFalse(claim_update(profile))
        with mock.patch.object(OfflineProvider, "rank_jobs") as ask:
            answer = self.client.post(reverse("ai_tools:recommended_jobs_update")).json()
        self.assertEqual((answer, ask.called), ({"updated": False, "waiting": True}, False))
        JobRecommendation.objects.update(tried_at=timezone.now() - timedelta(minutes=10))  # it never finished
        self.assertEqual(self.client.post(reverse("ai_tools:recommended_jobs_update")).json(), {"updated": True})

    def test_contact_details_are_not_sent(self):
        text = "Siti, siti@mail.com, 012-345 6789, +60 12-345 6789, https://linkedin.com/in/siti. Intern 2023 - 2026, CGPA 3.65"
        cleaned = without_contact_details(text)
        for part in ("siti@mail.com", "345", "linkedin"):
            self.assertNotIn(part, cleaned)
        self.assertIn("Intern 2023 - 2026, CGPA 3.65", cleaned)
        self.assertNotIn("student@example.com", candidate_payload(self.seeker.jobseeker_profile)["resume_text"])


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
        self.assertNotContains(self.client.get(self.url), "fair details have changed")  # makes no difference to the plan
        AgendaSession.objects.update(end_time="09:30")
        self.assertContains(self.client.get(self.url), "fair details have changed")

    def test_list_shows_the_next_fair_and_past_ones(self):
        url = reverse("ai_tools:fair_prep_list")
        self.assertContains(self.client.get(url), "Create my plan")
        self.client.post(self.url, {"goals": ["learn"]})
        page = self.client.get(url)
        self.assertContains(page, "Plan ready")
        self.assertEqual([row["booths"] for row in page.context["upcoming"]], [1])  # approved booths only
        AgendaSession.objects.update(end_time="09:30")
        self.assertContains(self.client.get(url), "Plan needs an update")
        CareerFair.objects.update(status="cancelled")
        page = self.client.get(url)
        self.assertEqual((len(page.context["upcoming"]), len(page.context["closed"])), (0, 1))
        self.assertContains(page, "View saved plan")
        self.client.force_login(make_jobseeker())
        self.assertContains(self.client.get(url), "Register for a career fair first")

    # --- the same goals always give the same plan ---
    def plan(self, *goals):
        self.client.post(self.url, {"goals": goals})
        return FairPlan.objects.get()

    def test_same_goals_give_the_same_plan_without_asking_the_ai_again(self):
        first = self.plan("job", "learn")
        calls = AIRequestLog.objects.count()
        again = self.plan("learn", "job")  # the order of the goals doesn't matter
        self.assertEqual((again.plan, again.generated_at), (first.plan, first.generated_at))
        self.assertEqual(AIRequestLog.objects.count(), calls)
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_changing_goals_and_back_gives_the_same_choices(self):
        def choices(plan):
            return plan.plan["schedule"], [(e["company"], e["score"]) for e in plan.plan["employers"]]
        first = choices(self.plan("job"))
        self.assertNotEqual(choices(self.plan("explore")), first)
        self.assertEqual(choices(self.plan("job")), first)

    def test_each_session_is_read_once_for_all_students(self):
        with mock.patch.object(OfflineProvider, "label_fair_items", autospec=True,
                               side_effect=OfflineProvider.label_fair_items) as read:
            self.plan("job")
            other = make_jobseeker()
            registration = FairRegistration.objects.create(fair=self.fair, job_seeker=other.jobseeker_profile)
            self.client.force_login(other)
            self.client.post(reverse("ai_tools:fair_prep", args=[registration.id]), {"goals": ["learn"]})
            self.assertEqual(read.call_count, 1)
            AgendaSession.objects.update(title="Docker and Kubernetes workshop")
            self.client.post(reverse("ai_tools:fair_prep", args=[registration.id]), {"goals": ["learn"]})
            self.assertEqual([item["title"] for item in read.call_args.args[1]], ["Docker and Kubernetes workshop"])

    def test_the_ai_reading_decides_what_a_vague_session_is_for(self):
        AgendaSession.objects.create(fair=self.fair, title="Coffee with alumni", session_type="talk",
                                     start_time="11:00", end_time="11:30")
        def read(provider, items):
            reply = [{"id": n, "network": 2 if i.get("title") == "Coffee with alumni" else 0, "skills": []}
                     for n, i in enumerate(items)]
            return clean_fair_labels({"results": reply}, items)
        with mock.patch.object(OfflineProvider, "label_fair_items", read):
            self.assertIn("Coffee with alumni", [s["title"] for s in self.plan("network").plan["sessions"]])
            self.assertNotIn("Coffee with alumni", [s["title"] for s in self.plan("job").plan["sessions"]])

    def test_busy_ai_gives_a_basic_plan_and_the_next_press_completes_it(self):
        with mock.patch.object(OfflineProvider, "label_fair_items", side_effect=AIServiceError("busy")):
            plan = self.plan("job")
        self.assertTrue(plan.is_basic and plan.plan["employers"])
        self.assertContains(self.client.get(self.url), "basic plan")
        with mock.patch.object(OfflineProvider, "fair_advice", side_effect=AIServiceError("busy")):
            self.assertTrue(self.plan("job").is_basic)
        plan = self.plan("job")
        self.assertFalse(plan.is_basic)
        self.assertTrue(plan.plan["employers"][0]["advice"])


class FairRulesTests(SimpleTestCase):
    """The fixed rules of the career fair plan (services/fair_rules.py)."""

    @staticmethod
    def booth(number, skills="Python", purpose="hiring", **extra):
        return {"id": number, "company": f"Company {number:02}", "booth_number": str(number), "field_of_study": "computing",
                "skills": skills.split(", ") if skills else [],
                "label": {"goals": fair_rules.BOOTH_PURPOSE_GOALS[purpose], "skills": []}, **extra}

    @staticmethod
    def talk(number, start, end, skills=(), title="Talk", topics="", **goals):
        label = {"goals": {"job": 0, "explore": 0, "learn": 0, "network": 0, **goals}, "skills": list(skills)}
        return {"id": number, "title": title, "topics": topics, "location": "", "start": start, "end": end, "label": label}

    def test_score_parts(self):
        booth = fair_rules.score_booth(self.booth(1, "Python, Docker"), "Python", "computing", ["job"])
        self.assertEqual((booth["parts"], booth["score"], booth["group"]), ({"skills": 30, "goals": 30, "field": 10}, 70, "must"))
        self.assertEqual((booth["matched"], booth["missing"]), (["Python"], ["Docker"]))

    def test_learning_goal_counts_the_skills_a_student_still_misses(self):
        def goal_points(skills, about="Python", field="computing"):
            return fair_rules.score_booth(self.booth(1, skills), about, field, ["learn"])["parts"]["goals"]
        self.assertEqual(goal_points("Python, Docker, REST API"), 30)
        self.assertEqual(goal_points("Python, Docker"), 15)
        self.assertEqual(goal_points("Python"), 0)                              # nothing new to learn there
        self.assertEqual(goal_points("Welding, CNC", field="business"), 0)      # not the student's area

    def test_many_booths_equal_scores_and_minimum(self):
        booths = [self.booth(n, "Python" if n % 4 == 0 else "Welding", "hiring" if n % 4 == 0 else "showcase") for n in range(1, 41)]
        suggested, others = fair_rules.rank_booths(booths, "Python", "", ["job"])
        self.assertEqual([b["id"] for b in suggested], list(range(4, 41, 4)))  # equal scores: alphabetical
        self.assertEqual(len(others), 30)
        self.assertEqual(fair_rules.rank_booths(list(reversed(booths)), "Python", "", ["job"])[0], suggested)
        self.assertEqual(len(fair_rules.rank_booths(booths, "", "", ["job"])[0]), 3)  # nothing matches: still three

    def day(self, start, end, talks=(), booths=30):
        items, visited = fair_rules.build_schedule(start, end, [self.booth(n) for n in range(1, booths + 1)], list(talks))
        return [f"{i['start']}-{i['end']} {i['kind']}" for i in items], len(visited)

    def test_short_fair_has_a_break_before_two_talks(self):
        rows, visits = self.day("09:00", "13:00", [self.talk(1, "11:00", "12:00"), self.talk(2, "12:00", "13:00")])
        self.assertEqual(rows, ["09:00-09:20 booth", "09:25-09:45 booth", "09:50-10:10 booth", "10:15-10:35 booth",
                                "10:35-11:00 break", "11:00-12:00 session", "12:00-13:00 session"])
        self.assertEqual(visits, 4)

    def test_full_day_has_lunch_and_breaks(self):
        rows, visits = self.day("09:00", "17:00")
        self.assertEqual(visits, 6)
        self.assertIn("10:35-10:50 break", rows)
        self.assertIn("12:30-13:30 lunch", self.day("09:00", "17:00", [self.talk(1, "14:00", "15:00")])[0])
        self.assertIn("12:30-13:30 lunch", self.day("09:00", "17:00", [self.talk(1, "11:00", "12:30")])[0])

    def test_lunch_moves_around_a_talk(self):
        self.assertIn("13:00-14:00 lunch", self.day("09:00", "17:00", [self.talk(1, "12:00", "13:00")])[0])
        self.assertIn("11:45-12:30 lunch", self.day("09:00", "17:00", [self.talk(1, "10:45", "11:45"), self.talk(2, "12:30", "14:30")])[0])

    def test_nobody_is_busy_for_too_long(self):
        """Any day: no overlaps, a rest in time, and lunch on a full day."""
        import random
        chance = random.Random(7)
        for _ in range(1500):
            start, end = chance.choice([("09:00", "17:00"), ("10:00", "16:00"), ("09:00", "13:00"), ("08:30", "18:00")])
            first, last = fair_rules.to_minutes(start), fair_rules.to_minutes(end)
            sessions = []
            for n in range(chance.randint(0, 8)):
                begin = chance.randrange(first, last - 90, 15)
                sessions.append(self.talk(n, fair_rules._to_text(begin), fair_rules._to_text(begin + chance.choice([30, 45, 60, 90])), learn=2))
            talks = fair_rules.choose_talks(sessions, ["learn"], [], "", start, end)
            items, _ = fair_rules.build_schedule(start, end, [self.booth(n) for n in range(1, 20)], talks)
            times = [(fair_rules.to_minutes(i["start"]), fair_rules.to_minutes(i["end"]), i["kind"]) for i in items]
            self.assertTrue(all(a[1] <= b[0] for a, b in zip(times, times[1:])), items)
            self.assertTrue(first <= times[0][0] and times[-1][1] <= last)
            self.assertEqual(sum(1 for t in times if t[2] == "session"), len(talks))
            if (start, end) != ("09:00", "13:00"):
                lunch = next(t for t in times if t[2] == "lunch")
                self.assertGreaterEqual(lunch[1] - lunch[0], 45)
            since = None
            for begin, finish, kind in times:
                if kind in ("lunch", "break", "free"):
                    since = None
                    continue
                since = begin if since is None else since
                self.assertLessEqual(finish - since, 120, items)  # two hours at most, and only for talks in a row

    def test_a_missing_skill_brings_in_the_session_that_teaches_it(self):
        api = self.talk(1, "10:00", "11:00", ["REST API"], learn=1)
        self.assertEqual(len(fair_rules.choose_talks([api], ["job"], ["REST API"], "Python", "09:00", "17:00")), 1)
        self.assertEqual(fair_rules.choose_talks([api], ["job"], [], "Python, REST API", "09:00", "17:00"), [])
        known = self.talk(2, "10:00", "11:00", ["REST API"], learn=2)
        self.assertEqual(fair_rules.choose_talks([known], ["learn"], [], "REST API", "09:00", "17:00"), [])  # nothing new to learn

    def test_talks_never_overlap_and_leave_time_for_booths(self):
        docker = self.talk(1, "10:00", "11:00", ["Docker"], learn=2)
        plain = self.talk(2, "10:30", "11:30", learn=2)
        self.assertEqual([t["id"] for t in fair_rules.choose_talks([plain, docker], ["learn"], ["Docker"], "", "09:00", "17:00")], [1])
        many = [self.talk(n, f"{9 + n:02}:00", f"{10 + n:02}:00", learn=2) for n in range(6)]
        self.assertEqual(len(fair_rules.choose_talks(many, ["learn"], [], "", "09:00", "17:00")), 3)
        self.assertEqual(len(fair_rules.choose_talks(many, ["learn"], [], "", "09:00", "13:00")), 2)

    def test_ai_labels_are_checked(self):
        items = [{"kind": "session", "title": "API", "type": "talk", "topics": ""},
                 {"kind": "booth", "purpose": "hiring", "roles": "Dev"},
                 {"kind": "session", "title": "Clinic", "type": "resume_clinic", "topics": ""}]
        reply = {"results": [{"id": 0, "learn": 2, "job": 9, "skills": ["rest api", "a, b"]}, {"id": 1, "job": 2, "skills": ["x"]}]}
        labels = clean_fair_labels(reply, items)
        self.assertEqual(labels[0], {"goals": {"job": 0, "explore": 0, "learn": 2, "network": 0}, "skills": ["REST API"]})
        self.assertEqual((labels[1]["goals"]["network"], labels[1]["skills"]), (1, []))
        self.assertEqual(labels[2], fair_rules.basic_label(items[2]))  # left out by the AI
        with self.assertRaises(AIResponseError):
            clean_fair_labels({"results": []}, items)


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

    def test_fair_plan_requests(self):
        provider = GeminiProvider(api_key="test-key", model="gemini-test")
        items = [{"kind": "session", "title": "Coffee with alumni", "type": "talk", "topics": ""}]
        labels = {"results": [{"id": 0, "job": 0, "explore": 1, "learn": 0, "network": 2, "skills": []}]}
        with mock.patch("urllib.request.urlopen", return_value=self.reply(labels)) as urlopen:
            self.assertEqual(provider.label_fair_items(items)[0]["goals"]["network"], 2)
        self.assertIn("Coffee with alumni", urlopen.call_args[0][0].data.decode())
        advice = {"booths": [{"id": 7, "advice": "Talk about your shop project."}, {"id": 99, "advice": "x"}], "summary": "Hi."}
        with mock.patch("urllib.request.urlopen", return_value=self.reply(advice)):
            result = provider.fair_advice({"skills": "Python"}, ["Network"], [{"id": 7, "company": "Acme"}], [])
        self.assertEqual(result, {"booths": {7: "Talk about your shop project."}, "summary": "Hi."})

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


class SkillCheckTests(TestCase):
    """The "Check with AI" button of the skills boxes."""

    def check(self, user, skills, **data):
        self.client.force_login(user)
        return self.client.post(reverse("ai_tools:check_skills"), {"skills": skills, **data})

    def test_suggests_spelling_and_capitals_for_employers_and_job_seekers(self):
        for user in (make_employer(), make_jobseeker()):
            suggestions = self.check(user, "dajngo, rest api, Python").json()["suggestions"]
            self.assertEqual([(s["from"], s["to"][0], s["reason"]) for s in suggestions],
                             [("dajngo", "Django", "Spelling"), ("rest api", "REST API", "Capital letters")])
        self.assertEqual(AIRequestLog.objects.filter(feature="skill_check").count(), 2)

    def test_quick_check_never_calls_the_ai(self):
        answer = self.check(make_employer(), "dajngo, python", quick="1").json()
        self.assertEqual([s["from"] for s in answer["suggestions"]], ["dajngo"])
        self.assertFalse(AIRequestLog.objects.exists())

    def test_only_signed_in_job_seekers_and_employers(self):
        self.assertEqual(self.client.post(reverse("ai_tools:check_skills"), {"skills": "x"}).status_code, 302)
        self.assertEqual(self.check(make_admin(), "dajngo").status_code, 403)

    def test_busy_or_switched_off_ai_still_gives_the_common_spellings(self):
        employer = make_employer()
        with mock.patch.object(OfflineProvider, "check_skills", side_effect=AIServiceError("busy")):
            answer = self.check(employer, "dajngo").json()
        self.assertIn("busy", answer["message"])
        self.assertEqual(answer["suggestions"][0]["to"], ["Django"])
        AISettings.objects.update_or_create(pk=1, defaults={"skill_check_enabled": False})
        self.assertIn("turned off", self.check(employer, "dajngo").json()["message"])

    def test_limit_per_account(self):
        employer = make_employer()
        with mock.patch("apps.ai_tools.views.skill_check.CHECKS_PER_HOUR", 1):
            self.check(employer, "dajngo")
            self.assertIn("many times", self.check(employer, "dajngo").json()["message"])

    def test_ai_reply_is_checked(self):
        skills = ["dajngo", "Docker Kubernetes", "asdfgh", "Preact", "postgresql", "GitLab", "batik printing"]
        reply = {"results": [
            {"item": "dajngo", "status": "fix", "correct": ["django"]},                     # capitals from our own list
            {"item": "Docker Kubernetes", "status": "split", "correct": ["docker", "Kubernetes"]},
            {"item": "asdfgh", "status": "not_skill", "correct": []},
            {"item": "Preact", "status": "fix", "correct": ["React"]},                      # a real skill is never changed
            {"item": "postgresql", "status": "ok", "correct": ["postgresql"]},
            {"item": "GitLab", "status": "not_skill"},
            {"item": "batik printing", "status": "fix", "correct": ["Batik Printing"]},
            {"item": "Hacking", "status": "fix", "correct": ["Invented"]}]}                 # not something the person typed
        self.assertEqual([(s["from"], s["to"], s["reason"]) for s in clean_skill_check(reply, skills)], [
            ("dajngo", ["Django"], "Spelling"), ("Docker Kubernetes", ["Docker", "Kubernetes"], "Comma missing"),
            ("asdfgh", [], "Not recognised as a skill"), ("postgresql", ["PostgreSQL"], "Capital letters"),
            ("batik printing", ["Batik Printing"], "Capital letters")])
        with self.assertRaises(AIResponseError):
            clean_skill_check({"results": "none"}, skills)

    def test_each_form_has_its_button(self):
        employer = make_employer()
        fair = make_fair()
        self.client.force_login(employer)
        for url in (reverse("jobs:create"), reverse("career_fairs:join", args=[fair.id])):
            self.assertContains(self.client.get(url), "Check with AI")
        self.client.force_login(make_jobseeker())
        page = self.client.get(reverse("accounts:profile"))
        self.assertContains(page, "Import from resume")
        self.assertNotContains(page, "Check with AI")


class SkillImportTests(TestCase):
    """The "Import from resume" button on the job seeker profile."""

    RESUME = """SKILLS
Programming: python (intermediate), HTML/CSS, reactjs
Soft skills: Teamwork, Communication
Languages: English, Malay
PROJECTS
- Built a shop with Django and MySQL"""

    def load(self, user, **data):
        self.client.force_login(user)
        return self.client.post(reverse("ai_tools:import_skills"), data)

    def test_new_skills_go_after_the_ones_already_there(self):
        answer = self.load(make_jobseeker(skills=""), skills="git, python").json()
        self.assertEqual((answer["skills"], answer["added"]), ("Git, Python, Django, SQL", 2))

    def test_a_file_chosen_but_not_saved_is_used_and_not_stored(self):
        user = make_jobseeker(with_resume=False)
        answer = self.load(user, skills="", resume=pdf_upload(self.RESUME)).json()
        self.assertEqual(answer["skills"], "Python, HTML, CSS, React")  # no soft skills or languages
        self.assertIsNone(user.jobseeker_profile.profile_resume)

    def test_problems_are_explained(self):
        user = make_jobseeker(with_resume=False)
        self.assertIn("Choose your resume", self.load(user, skills="").json()["message"])
        wrong = SimpleUploadedFile("cv.pdf", b"not a pdf")
        self.assertIn("not a valid PDF", self.load(user, skills="", resume=wrong).json()["message"])
        with mock.patch.object(OfflineProvider, "import_skills", side_effect=AIServiceError("busy")):
            answer = self.load(user, skills="", resume=pdf_upload(self.RESUME)).json()
        self.assertIn("busy", answer["message"])
        self.assertIn("Python", answer["skills"])

    def test_only_for_job_seekers(self):
        self.assertEqual(self.load(make_employer()).status_code, 403)

    def test_ai_reply_is_checked(self):
        reply = {"skills": [{"skill": "python", "written": "python (intermediate)"}, {"skill": "React", "written": "reactjs"},
                            {"skill": "Docker", "written": "Docker"},          # not in the resume
                            {"skill": "Flask"},                                # doesn't say where
                            {"skill": "Teamwork", "written": "Teamwork"}, {"skill": "English", "written": "English"},
                            {"skill": "MySQL", "written": "Django and MySQL"}, {"skill": "mysql", "written": "MySQL"}]}
        self.assertEqual(clean_skill_import(reply, self.RESUME), ["Python", "React", "MySQL"])
        with self.assertRaises(AIResponseError):
            clean_skill_import({}, self.RESUME)
