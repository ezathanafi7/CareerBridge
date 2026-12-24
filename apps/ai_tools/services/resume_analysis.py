"""F15 Analyse and Evaluate Resume."""
from apps.core.skills import without_typos

from ..models import AIFeature, AISettings, ResumeAnalysis
from .providers import call_ai


def job_payload(job):
    return {"title": job.title, "skills": without_typos(job.skills_required), "description": job.description,
            "requirements": job.requirements}


def analyse_resume(profile, resume, job):
    """Score the resume's text against the vacancy and save it to the history (REQ_F089 - REQ_F095).

    The caller checks first that the resume has text (REQ_F088). Raises AIUnavailable on failure.
    """
    result, provider = call_ai(AIFeature.ANALYSIS, "analyse", resume.extracted_text, job_payload(job))
    return ResumeAnalysis.objects.create(
        job_seeker=profile, resume=resume, job=job, job_title=job.title, resume_text=resume.extracted_text,
        overall_score=result["overall_score"], breakdown=result["breakdown"],
        matched_keywords=result["matched_keywords"], missing_keywords=result["missing_keywords"],
        recommendations=result["recommendations"], provider=provider,
    )


def can_offer_verified_resume(analysis, ai_settings=None):
    """REQ_F096, REQ_F097: below the Admin's threshold, generation enabled, and the vacancy still exists."""
    ai_settings = ai_settings or AISettings.load()
    return (ai_settings.generation_enabled and analysis.job_id is not None
            and analysis.overall_score < ai_settings.resume_threshold)
