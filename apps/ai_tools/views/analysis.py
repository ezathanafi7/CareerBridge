"""F15 Analyse and Evaluate Resume."""
from django.conf import settings
from django.shortcuts import get_object_or_404, redirect, render

from apps.accounts.services import get_jobseeker_profile, save_resume
from apps.applications.models import Application
from apps.core.decorators import jobseeker_required
from apps.core.pagination import paginate

from ..forms import AnalysisForm
from ..models import ResumeAnalysis
from ..services.providers import AIUnavailable
from ..services.resume_analysis import analyse_resume, can_offer_verified_resume
from . import ai_settings, feature_disabled

NO_TEXT_MESSAGE = ("We could not read any text from this PDF. It may be a scanned image. "
                   "Please upload a text-based PDF (for example, exported from Word or Google Docs).")


@jobseeker_required
def analyse(request):
    if not ai_settings().analysis_enabled:
        return feature_disabled(request, "Resume analysis")
    profile = get_jobseeker_profile(request.user)
    profile_resume = profile.profile_resume
    form = AnalysisForm(request.POST or None, request.FILES or None, profile_resume=profile_resume,
                        initial={"job": request.GET.get("job")})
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
    return render(request, "ai_tools/analyse.html", {"form": form, "profile_resume": profile_resume,
                                                     "ai_provider": settings.AI_PROVIDER})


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
