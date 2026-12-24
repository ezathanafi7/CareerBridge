"""F17 View Recommended Jobs."""
import hashlib
import json
import re
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from apps.core.skills import clean_skills_text, mentioned_in, without_typos
from apps.jobs.models import JobPosting

from ..models import AIFeature, JobRecommendation
from .providers import call_ai

MAX_CANDIDATES = 15  # how many vacancies are sent to the AI at most (REQ_F107)
RETRY_AFTER = timedelta(minutes=5)  # after a failed automatic update, wait before trying again
STUCK_AFTER = timedelta(minutes=2)   # an update that never finished (e.g. the server restarted) no longer counts as busy
CONTACT_RE = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+|(https?://|www\.)\S+|(?<!\d)\+\d[\d\s-]{7,14}\d|(?<!\d)0\d[\d\s-]{6,10}\d")


def has_enough_information(profile):
    """REQ_F112: skills in the profile or a resume with text."""
    resume = profile.profile_resume
    return bool(profile.skills.strip() or (resume and resume.has_text))


def without_contact_details(text):
    """Remove email addresses, phone numbers and links: they are not needed for ranking jobs."""
    return CONTACT_RE.sub("", text)


def candidate_payload(profile):
    resume = profile.profile_resume
    return {"skills": without_typos(profile.skills), "field_of_study": profile.field_of_study,
            "experience_summary": without_contact_details(profile.experience_summary),
            "resume_text": without_contact_details(resume.extracted_text)[:6000] if resume else ""}


def prefilter(profile, candidate):
    """REQ_F107, REQ_F110: open vacancies not applied to, sharing a skill or the field of study."""
    about = f"{candidate['skills']}\n{candidate['resume_text']}"
    jobs = (JobPosting.objects.visible().exclude(applications__applicant=profile).select_related("employer"))
    scored = []
    for job in jobs:
        matches = sum(1 for skill in clean_skills_text(job.skills_required) if mentioned_in(about, skill))
        same_field = bool(profile.field_of_study) and job.field_of_study == profile.field_of_study
        if matches or same_field:
            scored.append((matches + same_field, job))
    scored.sort(key=lambda pair: (-pair[0], -pair[1].id))
    return [job for _, job in scored[:MAX_CANDIDATES]]


def profile_key(candidate):
    return hashlib.sha256(json.dumps(candidate, sort_keys=True).encode()).hexdigest()


def update_recommendations(profile):
    """Ask the AI to rank the matching vacancies, highest score first (REQ_F108, REQ_F109), and save the result.

    Raises AIUnavailable; the previous result is then kept.
    """
    candidate = candidate_payload(profile)
    jobs = prefilter(profile, candidate)
    saved, _ = JobRecommendation.objects.get_or_create(job_seeker=profile)
    saved.tried_at, saved.is_running = timezone.now(), True
    saved.save(update_fields=["tried_at", "is_running"])
    try:
        ranked, provider = _rank(candidate, jobs)
    except Exception:
        saved.is_running = False
        saved.save(update_fields=["is_running"])
        raise
    saved.results = [{"job_id": r["job_id"], "score": r["score"], "reason": r["reason"]} for r in ranked]
    saved.provider = provider
    saved.profile_key, saved.compared_jobs = profile_key(candidate), [job.id for job in jobs]
    saved.updated_at, saved.tried_at, saved.is_running = timezone.now(), None, False
    saved.save()


def _rank(candidate, jobs):
    """(ranked vacancies, provider). Without matching vacancies the AI is not asked."""
    ranked, provider = [], ""
    if jobs:
        payload = [{"id": job.id, "title": job.title, "skills": without_typos(job.skills_required),
                    "field_of_study": job.field_of_study, "description": job.description[:800]} for job in jobs]
        ranked, provider = call_ai(AIFeature.RECOMMENDATION, "rank_jobs", candidate, payload)
        ranked = sorted(ranked, key=lambda r: -r["score"])
    return ranked, provider


def claim_update(profile):
    """True for the one page that may start the update, so two open pages don't ask the AI for the same thing."""
    saved, _ = JobRecommendation.objects.get_or_create(job_seeker=profile)
    now = timezone.now()
    free = Q(is_running=False) | Q(tried_at__isnull=True) | Q(tried_at__lt=now - STUCK_AFTER)
    return JobRecommendation.objects.filter(free, pk=saved.pk).update(is_running=True, tried_at=now) == 1


def saved_recommendations(profile):
    """The saved results as {results, provider, updated_at}, or None if there are none yet.

    Vacancies that have closed, or that the job seeker has applied for since, are left out.
    """
    saved = JobRecommendation.objects.filter(job_seeker=profile, updated_at__isnull=False).first()
    if saved is None:
        return None
    jobs = (JobPosting.objects.visible().exclude(applications__applicant=profile)
            .select_related("employer").in_bulk([item["job_id"] for item in saved.results]))
    results = [{"job": jobs[item["job_id"]], "score": item["score"], "reason": item["reason"]}
               for item in saved.results if item["job_id"] in jobs]
    return {"results": results, "provider": saved.provider, "updated_at": saved.updated_at}


def update_state(profile):
    """What the page should do by itself: "due" (start an update), "running" (wait for it) or "" (nothing).

    Due the first time, when the profile or resume changed, and when there is a new matching vacancy. So the AI is not
    asked for nothing. Without skills or a resume there is nothing to compare.
    """
    if not has_enough_information(profile):
        return ""
    saved = JobRecommendation.objects.filter(job_seeker=profile).first()
    if saved and saved.tried_at:
        waited = timezone.now() - saved.tried_at
        if saved.is_running and waited < STUCK_AFTER:
            return "running"
        if waited < RETRY_AFTER:
            return ""
    if saved is None or saved.updated_at is None or _out_of_date(profile, saved):
        return "due"
    return ""


def _out_of_date(profile, saved):
    candidate = candidate_payload(profile)
    if profile_key(candidate) != saved.profile_key:
        return True
    return any(job.id not in saved.compared_jobs for job in prefilter(profile, candidate))
