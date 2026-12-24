"""F18 Prepare for Career Fair with AI."""
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.career_fairs.models import FairRegistration
from apps.career_fairs.services import approved_participants
from apps.core.decorators import jobseeker_required

from ..forms import FairGoalsForm
from ..models import FairGoal, FairPlan
from ..services.fair_prep import can_prepare, generate_plan, journey, plan_is_outdated
from . import ai_settings, feature_disabled

GOAL_CARDS = {  # icon and one line of explanation for each goal
    FairGoal.JOB: ("bi-briefcase", "Meet employers who are hiring"),
    FairGoal.EXPLORE: ("bi-compass", "See what companies and jobs are like"),
    FairGoal.LEARN: ("bi-mortarboard", "Fill the gaps in your skills"),
    FairGoal.NETWORK: ("bi-people", "Talk to people in your field"),
}


@jobseeker_required
def fair_prep_list(request):
    if not ai_settings().fair_prep_enabled:
        return feature_disabled(request, "Career fair preparation")
    registrations = (FairRegistration.objects.filter(job_seeker__user=request.user)
                     .select_related("fair", "job_seeker", "plan").order_by("fair__date", "fair__start_time"))
    upcoming = [_upcoming_row(r) for r in registrations if can_prepare(r)]
    closed = [{"registration": r, "plan": getattr(r, "plan", None)} for r in registrations if not can_prepare(r)]
    return render(request, "ai_tools/fair_prep_list.html", {
        "upcoming": upcoming, "closed": closed[::-1],  # the most recent past fair first
        "has_plan": any(row["plan"] for row in [*upcoming, *closed]),
    })


def _upcoming_row(registration):
    fair, plan = registration.fair, getattr(registration, "plan", None)
    return {"registration": registration, "plan": plan, "days_left": (fair.date - timezone.localdate()).days,
            "booths": approved_participants(fair).count(), "sessions": fair.sessions.count(),
            "outdated": bool(plan and plan_is_outdated(plan)),
            "goals": [{"label": goal.label, "icon": icon} for goal, (icon, _) in GOAL_CARDS.items()
                      if plan and goal in plan.goals]}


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
            plan, changed = generate_plan(registration, form.cleaned_data["goals"])
            if changed:
                messages.success(request, "Your career fair plan has been saved.")
            else:
                messages.info(request, "Your plan is up to date. Your goals, profile and the fair haven't changed.")
            return redirect("ai_tools:fair_prep", registration_id=registration.id)
    chosen = form["goals"].value() or []
    plan_data = plan.plan if plan else {}
    return render(request, "ai_tools/fair_prep.html", {
        "goal_options": [{"value": goal.value, "label": goal.label, "icon": icon, "hint": hint, "checked": goal in chosen}
                         for goal, (icon, hint) in GOAL_CARDS.items()],
        "journey": journey(plan_data),
        "more_count": len(plan_data.get("extra", [])) + len(plan_data.get("others", [])),
        "covered_count": sum(1 for skill in plan_data.get("skills_to_learn", []) if skill["in_plan"]),
        "registration": registration, "fair": registration.fair, "form": form, "plan": plan,
        "eligible": eligible, "outdated": bool(plan and plan_is_outdated(plan)),
    })
