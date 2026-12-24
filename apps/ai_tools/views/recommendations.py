"""F17 View Recommended Jobs."""
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST

from apps.accounts.services import get_jobseeker_profile
from apps.core.decorators import jobseeker_required

from ..services.providers import AIUnavailable
from ..services.recommendations import (
    claim_update,
    has_enough_information,
    saved_recommendations,
    update_recommendations,
    update_state,
)
from . import ai_settings, feature_disabled


@jobseeker_required
def recommended_jobs(request):
    """GET shows the saved results; POST (the button) asks the AI for new ones."""
    if not ai_settings().recommendation_enabled:
        return feature_disabled(request, "Job recommendation")
    profile = get_jobseeker_profile(request.user)
    context = {"needs_profile": not has_enough_information(profile)}  # REQ_F112
    if not context["needs_profile"]:
        if request.method == "POST":
            try:
                update_recommendations(profile)
            except AIUnavailable as error:
                context["error"] = str(error)
        context["saved"] = saved_recommendations(profile)
        context["update_state"] = update_state(profile)
    return render(request, "ai_tools/recommended_jobs.html", context)


@jobseeker_required
@require_POST
def recommended_jobs_update(request):
    """Called by the dashboard, Find jobs and Recommended jobs pages (static/js/app.js), so nobody has to press a button.

    {"updated": true} when there are new results; {"waiting": true} when another page is already getting them.
    """
    profile = get_jobseeker_profile(request.user)
    state = update_state(profile) if ai_settings().recommendation_enabled else ""
    if state == "due" and claim_update(profile):
        try:
            update_recommendations(profile)
        except AIUnavailable:
            return JsonResponse({"updated": False})  # any earlier results stay on the page
        return JsonResponse({"updated": True})
    return JsonResponse({"updated": False, "waiting": state != ""})
