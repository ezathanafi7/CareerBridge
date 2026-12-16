"""F16 Generate Verified Resume."""
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from apps.accounts.services import get_jobseeker_profile
from apps.core.decorators import jobseeker_required
from apps.core.pdf import build_resume_pdf

from ..forms import VerifiedResumeEditForm
from ..models import ResumeAnalysis, VerifiedResume
from ..services.providers import AIUnavailable
from ..services.resume_analysis import can_offer_verified_resume
from ..services.verified_resume import (compare_lines, generate_verified_resume, rescore, resolve_flag,
                                        update_content)
from . import ai_settings, feature_disabled


def _own_verified(request, id):
    return get_object_or_404(VerifiedResume.objects.select_related("analysis__job"), id=id,
                             job_seeker__user=request.user)


@jobseeker_required
@require_POST
def generate(request, analysis_id):
    analysis = get_object_or_404(ResumeAnalysis.objects.select_related("job"), id=analysis_id,
                                 job_seeker__user=request.user)
    settings_row = ai_settings()
    if not settings_row.generation_enabled:
        return feature_disabled(request, "Verified resume generation")
    if not can_offer_verified_resume(analysis, settings_row):  # REQ_F097
        messages.info(request, f"Verified resume generation is offered only when the score is below "
                               f"{settings_row.resume_threshold}%.")
        return redirect("ai_tools:analysis_detail", id=analysis.id)
    try:
        verified = generate_verified_resume(analysis, get_jobseeker_profile(request.user))
    except AIUnavailable as error:
        messages.error(request, str(error))
        return redirect("ai_tools:analysis_detail", id=analysis.id)
    return redirect("ai_tools:verified_detail", id=verified.id)


@jobseeker_required
def verified_detail(request, id):
    verified = _own_verified(request, id)
    return render(request, "ai_tools/verified_detail.html", {
        "verified": verified,
        "rows": compare_lines(verified.original_text, verified.content),
        "form": VerifiedResumeEditForm(initial={"content": verified.content}),
    })


@jobseeker_required
@require_POST
def edit(request, id):
    verified = _own_verified(request, id)
    form = VerifiedResumeEditForm(request.POST)
    if not form.is_valid():
        return render(request, "ai_tools/verified_detail.html", {
            "verified": verified, "rows": compare_lines(verified.original_text, verified.content), "form": form,
        })
    update_content(verified, form.cleaned_data["content"], get_jobseeker_profile(request.user))
    messages.success(request, "Your changes have been saved. Re-score the resume to see its new score.")
    if verified.pending_flags:
        messages.warning(request, "Some items need your decision before you can download the resume.")
    return redirect("ai_tools:verified_detail", id=verified.id)


@jobseeker_required
@require_POST
def flag(request, id, flag_id):
    verified = _own_verified(request, id)
    action = request.POST.get("action")
    if action in ("remove", "confirm") and resolve_flag(verified, flag_id, action):
        messages.success(request, "Item removed from the resume." if action == "remove" else "Item confirmed.")
    return redirect("ai_tools:verified_detail", id=verified.id)


@jobseeker_required
@require_POST
def rescore_view(request, id):
    verified = _own_verified(request, id)
    if verified.analysis.job is None:
        messages.error(request, "The vacancy for this analysis no longer exists, so it cannot be re-scored.")
    else:
        try:
            rescore(verified)
        except AIUnavailable as error:
            messages.error(request, str(error))
        else:
            messages.success(request, f"New score: {verified.new_score}/100 "
                                      f"(was {verified.analysis.overall_score}/100).")
    return redirect("ai_tools:verified_detail", id=verified.id)


@jobseeker_required
def download(request, id):
    verified = _own_verified(request, id)
    if not verified.can_download:  # REQ_F101
        messages.error(request, "Remove or confirm every flagged item before downloading.")
        return redirect("ai_tools:verified_detail", id=verified.id)
    name = slugify(f"{verified.job_seeker.full_name} resume v{verified.version}") or "resume"
    response = HttpResponse(build_resume_pdf(f"Resume - {verified.job_seeker.full_name}", verified.content),
                            content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{name}.pdf"'
    return response
