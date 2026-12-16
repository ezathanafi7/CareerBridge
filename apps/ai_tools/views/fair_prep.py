"""F18 Prepare for Career Fair with AI."""
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from apps.career_fairs.models import FairRegistration
from apps.core.decorators import jobseeker_required

from ..forms import FairGoalsForm
from ..models import FairPlan
from ..services.fair_prep import can_prepare, generate_plan, plan_is_outdated
from ..services.providers import AIUnavailable
from . import ai_settings, feature_disabled


@jobseeker_required
def fair_prep_list(request):
    if not ai_settings().fair_prep_enabled:
        return feature_disabled(request, "Career fair preparation")
    registrations = (FairRegistration.objects.filter(job_seeker__user=request.user)
                     .select_related("fair").order_by("fair__date"))
    rows = [{"registration": r, "eligible": can_prepare(r), "plan": FairPlan.objects.filter(registration=r).first()}
            for r in registrations]
    return render(request, "ai_tools/fair_prep_list.html", {"rows": rows})


@jobseeker_required
def fair_prep(request, registration_id):
    if not ai_settings().fair_prep_enabled:
        return feature_disabled(request, "Career fair preparation")
    registration = get_object_or_404(FairRegistration.objects.select_related("fair", "job_seeker"),
                                     id=registration_id, job_seeker__user=request.user)
    plan = FairPlan.objects.filter(registration=registration).first()
    eligible = can_prepare(registration)
    form = FairGoalsForm(request.POST or None, initial={"goals": plan.goals if plan else []})
    if request.method == "POST":
        if not eligible:
            messages.error(request, "A plan can only be prepared for a published fair that has not ended.")
            return redirect("ai_tools:fair_prep_list")
        if form.is_valid():
            try:
                plan = generate_plan(registration, form.cleaned_data["goals"])
            except AIUnavailable as error:
                messages.error(request, str(error))
            else:
                messages.success(request, "Your career fair plan has been saved.")
                return redirect("ai_tools:fair_prep", registration_id=registration.id)
    return render(request, "ai_tools/fair_prep.html", {
        "registration": registration, "fair": registration.fair, "form": form, "plan": plan,
        "eligible": eligible, "outdated": bool(plan and plan_is_outdated(plan)),
    })
