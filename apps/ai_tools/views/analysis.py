"""F15 Analyse and Evaluate Resume."""
from django.conf import settings
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.accounts.services import get_jobseeker_profile, save_resume
from apps.applications.models import Application
from apps.core.decorators import jobseeker_required
from apps.core.pagination import paginate
from apps.jobs.models import JobPosting

from ..forms import AnalysisForm
from ..models import ResumeAnalysis
from ..prompts import RUBRIC
from ..services.providers import AIUnavailable
from ..services.resume_analysis import analyse_resume, can_offer_verified_resume
from . import ai_settings, feature_disabled

NO_TEXT_MESSAGE = ("We could not read any text from this PDF. It may be a scanned image. "
                   "Please upload a text-based PDF (for example, exported from Word or Google Docs).")


# Shown in the tutorial under the form; the weights come from the real rubric
RUBRIC_HINTS = {"keywords": "Skills and terms the job asks for", "structure": "Clear, standard headings",
                "clarity": "Short points that show results", "completeness": "Contact, education, skills, experience"}


def job_cards(form, profile, from_job):
    """The jobs to choose from: the one they came from first, then the latest saved, each with its last score."""
    saved_order = list(profile.saved_jobs.values_list("job_id", flat=True))
    jobs = sorted(form.fields["job"].queryset,
                  key=lambda job: (job.id != from_job, saved_order.index(job.id) if job.id in saved_order else -1))
    last_scores = {}
    for analysis in ResumeAnalysis.objects.filter(job_seeker=profile, job__in=jobs):  # newest first
        last_scores.setdefault(analysis.job_id, analysis.overall_score)
    chosen = str(form["job"].value() or (jobs[0].id if jobs else ""))
    today = timezone.localdate()
    return [{"job": job, "last_score": last_scores.get(job.id), "days_left": (job.closing_date - today).days,
             "chosen": str(job.id) == chosen, "saved": job.id in saved_order} for job in jobs]


@jobseeker_required
def analyse(request):
    """Choose a saved job and a resume. ?job=<id> adds that vacancy to the list, even if it isn't saved."""
    if not ai_settings().analysis_enabled:
        return feature_disabled(request, "Resume analysis")
    profile = get_jobseeker_profile(request.user)
    profile_resume = profile.profile_resume
    from_job = int(request.GET["job"]) if request.GET.get("job", "").isdecimal() else None
    form = AnalysisForm(request.POST or None, request.FILES or None, profile=profile, from_job=from_job,
                        initial={"job": from_job})
    if request.method == "POST" and form.is_valid():
        if form.cleaned_data["resume_choice"] == AnalysisForm.UPLOAD:
            resume = save_resume(profile, form.cleaned_data["new_resume"], make_profile_resume=False)
        else:
            resume = profile_resume
        if not resume.has_text:  # REQ_F088
            form.add_error(None, NO_TEXT_MESSAGE)
        else:
            try:
                analysis = analyse_resume(profile, resume, form.cleaned_data["job"])
            except AIUnavailable as error:
                form.add_error(None, str(error))
            else:
                return redirect("ai_tools:analysis_detail", id=analysis.id)
    return render(request, "ai_tools/analyse.html", {
        "form": form, "profile_resume": profile_resume, "ai_provider": settings.AI_PROVIDER,
        "cards": job_cards(form, profile, from_job), "resume_choice": form["resume_choice"].value(),
        "threshold": ai_settings().resume_threshold, "max_bytes": settings.RESUME_MAX_BYTES,
        "rubric": sorted(({"label": name.title(), "weight": weight, "hint": RUBRIC_HINTS[name]}
                          for name, (weight, _) in RUBRIC.items()), key=lambda part: -part["weight"]),
    })


@jobseeker_required
def analyse_job(request, job_id):
    """The button on a vacancy page: analyse the profile resume for this vacancy and go straight to the score."""
    form_url = f"{reverse('ai_tools:analyse')}?job={job_id}"
    if request.method != "POST":
        return redirect(form_url)
    if not ai_settings().analysis_enabled:
        return feature_disabled(request, "Resume analysis")
    job = JobPosting.objects.visible().filter(id=job_id).first()
    if job is None:
        messages.error(request, "This vacancy is closed, so your resume can't be compared with it.")
        return redirect("jobs:list")
    profile = get_jobseeker_profile(request.user)
    resume = profile.profile_resume
    if resume is None:
        messages.info(request, "Add a resume below to compare it with this job.")
        return redirect(form_url)
    if not resume.has_text:  # REQ_F088
        messages.error(request, NO_TEXT_MESSAGE)
        return redirect(form_url)
    try:
        analysis = analyse_resume(profile, resume, job)
    except AIUnavailable as error:
        messages.error(request, str(error))
        return redirect("jobs:detail", id=job.id)
    return redirect("ai_tools:analysis_detail", id=analysis.id)


@jobseeker_required
def analysis_history(request):
    analyses = ResumeAnalysis.objects.filter(job_seeker__user=request.user).prefetch_related("verified_resumes")
    return render(request, "ai_tools/analysis_history.html", {"page_obj": paginate(request, analyses, 15)})


@jobseeker_required
def analysis_detail(request, id):
    analysis = get_object_or_404(ResumeAnalysis.objects.select_related("job__employer", "resume"),
                                 id=id, job_seeker__user=request.user)
    settings_row = ai_settings()
    job = analysis.job
    return render(request, "ai_tools/analysis_detail.html", {
        "analysis": analysis,
        "threshold": settings_row.resume_threshold,
        "offer_verified": can_offer_verified_resume(analysis, settings_row),
        "versions": analysis.verified_resumes.all(),
        "can_apply": bool(job and job.is_open and not Application.objects.filter(
            job=job, applicant=analysis.job_seeker).exists()),
    })
