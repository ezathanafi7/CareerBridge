"""The AI buttons beside the skills boxes, called by static/js/app.js. They fill in or suggest, and save nothing.

- "Check with AI" (vacancy and career fair forms) corrects what was typed.
- "Import from resume" (job seeker profile) reads the skills from the resume.
"""
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from apps.accounts.models import Role
from apps.accounts.services import get_jobseeker_profile
from apps.core.decorators import jobseeker_required, role_required
from apps.core.pdf import extract_pdf_text
from apps.core.skills import MAX_SKILLS, add_skills, clean_skills_text, spelling_suggestions
from apps.core.validators import validate_resume_pdf

from ..models import AIFeature
from ..services.offline import known_skills_in_resume
from ..services.providers import AIUnavailable, call_ai
from . import ai_settings

CHECKS_PER_HOUR = 30  # AI checks per account
MAX_LENGTH = 1000
MAX_RESUME_LENGTH = 15000


def _too_many(user):
    key = f"skill-check:{user.id}"
    cache.add(key, 0, timeout=60 * 60)
    try:
        return cache.incr(key) > CHECKS_PER_HOUR
    except ValueError:  # the counter expired between the two lines above
        return False


@role_required(Role.EMPLOYER, Role.JOB_SEEKER)
@require_POST
def check_skills(request):
    """Reply with suggestions for the skills typed so far.

    quick=1 (sent when the form is submitted) uses only our own list of skills, so it is instant and never calls the AI.
    If the AI can't be used, the quick check is the answer, with a message that says so.
    """
    text = request.POST.get("skills", "")[:MAX_LENGTH]
    if request.POST.get("quick"):
        return JsonResponse({"suggestions": spelling_suggestions(text)})
    skills = clean_skills_text(text)[:MAX_SKILLS]
    if not skills:
        return JsonResponse({"suggestions": [], "message": "Enter at least one skill first."})
    if not ai_settings().skill_check_enabled:
        message = "The AI check is turned off, so only common spellings were checked."
    elif _too_many(request.user):
        message = "You have used the AI check many times this hour, so only common spellings were checked."
    else:
        try:
            suggestions, _ = call_ai(AIFeature.SKILL_CHECK, "check_skills", skills)
            return JsonResponse({"suggestions": suggestions})
        except AIUnavailable:
            message = "The AI is busy right now, so only common spellings were checked."
    return JsonResponse({"suggestions": spelling_suggestions(text, capitals=True), "message": message})


def _resume_text(request):
    """(text, problem): the PDF chosen on the page but not saved yet, or else the saved profile resume."""
    chosen = request.FILES.get("resume")
    if chosen:
        try:
            validate_resume_pdf(chosen)
        except ValidationError as error:
            return "", error.messages[0]
        text = extract_pdf_text(chosen)
    else:
        resume = get_jobseeker_profile(request.user).profile_resume
        if resume is None:
            return "", "Choose your resume (PDF) first, then import your skills."
        text = resume.extracted_text
    if not text.strip():
        return "", "No text could be read from this PDF. Use one exported from Word or Google Docs, not a scan."
    return text[:MAX_RESUME_LENGTH], ""


@jobseeker_required
@require_POST
def import_skills(request):
    """Reply with the skills box filled in: what is already there, then the job skills found in the resume."""
    text, problem = _resume_text(request)
    if problem:
        return JsonResponse({"message": problem})
    note = ""
    if not ai_settings().skill_check_enabled:
        note = "The AI is turned off, so only common skills were found."
    elif _too_many(request.user):
        note = "You have used the AI many times this hour, so only common skills were found."
    else:
        try:
            found, _ = call_ai(AIFeature.SKILL_CHECK, "import_skills", text)
        except AIUnavailable:
            note = "The AI is busy right now, so only common skills were found."
    if note:
        found = known_skills_in_resume(text)
    if not found:
        return JsonResponse({"message": f"{note} No job skills were found in your resume.".strip()})
    skills, added = add_skills(request.POST.get("skills", "")[:MAX_LENGTH], found)
    return JsonResponse({"skills": skills, "added": len(added), "message": note})
