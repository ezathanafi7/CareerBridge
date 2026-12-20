"""F17 View Recommended Jobs."""
from apps.core.skills import clean_skills_text, mentioned_in
from apps.jobs.models import JobPosting

from ..models import AIFeature
from .providers import call_ai

MAX_CANDIDATES = 15  # how many vacancies are sent to the AI at most (REQ_F107)


def has_enough_information(profile):
    """REQ_F112: skills in the profile or a resume with text."""
    resume = profile.profile_resume
    return bool(profile.skills.strip() or (resume and resume.has_text))


def candidate_payload(profile):
    resume = profile.profile_resume
    return {"skills": profile.skills, "field_of_study": profile.field_of_study,
            "experience_summary": profile.experience_summary,
            "resume_text": resume.extracted_text[:6000] if resume else ""}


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


def recommend_jobs(profile):
    """Ranked [{job, score, reason}], highest score first (REQ_F108, REQ_F109). Raises AIUnavailable."""
    candidate = candidate_payload(profile)
    jobs = prefilter(profile, candidate)
    if not jobs:
        return [], None
    payload = [{"id": job.id, "title": job.title, "skills": job.skills_required, "field_of_study": job.field_of_study,
                "description": job.description[:800]} for job in jobs]
    results, provider = call_ai(AIFeature.RECOMMENDATION, "rank_jobs", candidate, payload)
    by_id = {job.id: job for job in jobs}
    ranked = [{"job": by_id[r["job_id"]], "score": r["score"], "reason": r["reason"]} for r in results]
    ranked.sort(key=lambda r: -r["score"])
    return ranked, provider


# ---- Latest results, kept for this login so Find jobs can show them without asking the AI again ----

SESSION_KEY = "recommended_jobs"


def remember(session, results, provider):
    session[SESSION_KEY] = {"provider": provider, "results": [
        {"job_id": r["job"].id, "score": r["score"], "reason": r["reason"]} for r in results]}


def remembered(session, profile):
    """(results, provider) from the latest run, or (None, None) if the AI has not been asked in this login.

    Vacancies that have closed, or that the job seeker has applied for since, are left out.
    """
    saved = session.get(SESSION_KEY)
    if saved is None:
        return None, None
    ids = [item["job_id"] for item in saved["results"]]
    jobs = (JobPosting.objects.visible().exclude(applications__applicant=profile)
            .select_related("employer").in_bulk(ids))
    results = [{"job": jobs[item["job_id"]], "score": item["score"], "reason": item["reason"]}
               for item in saved["results"] if item["job_id"] in jobs]
    return results, saved["provider"]
