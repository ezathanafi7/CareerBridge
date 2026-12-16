"""F17 View Recommended Jobs."""
from django.shortcuts import render

from apps.accounts.services import get_jobseeker_profile
from apps.core.decorators import jobseeker_required

from ..services.providers import AIUnavailable
from ..services.recommendations import has_enough_information, recommend_jobs
from . import ai_settings, feature_disabled


@jobseeker_required
def recommended_jobs(request):
    """GET shows the page; POST asks the AI (so a page refresh does not use the API again)."""
    if not ai_settings().recommendation_enabled:
        return feature_disabled(request, "Job recommendation")
    profile = get_jobseeker_profile(request.user)
    context = {"needs_profile": not has_enough_information(profile)}  # REQ_F112
    if request.method == "POST" and not context["needs_profile"]:
        try:
            context["results"], context["provider"] = recommend_jobs(profile)
        except AIUnavailable as error:
            context["error"] = str(error)
        context["generated"] = True
    return render(request, "ai_tools/recommended_jobs.html", context)
