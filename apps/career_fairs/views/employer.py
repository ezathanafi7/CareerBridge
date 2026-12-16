"""F12 Join Career Fair and Provide Fair Details (employers)."""
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.services import get_company
from apps.core.decorators import employer_required

from ..forms import ParticipationForm
from ..models import CareerFair, FairParticipation
from ..services import fairs_open_for_employers


@employer_required
def employer_fairs(request):
    """Fairs open for participation, and this employer's requests with status and booth (REQ_F067, REQ_F071)."""
    company = get_company(request.user)
    participations = company.fair_participations.select_related("fair").order_by("-fair__date")
    joined_ids = {p.fair_id for p in participations}
    open_fairs = [fair for fair in fairs_open_for_employers() if fair.id not in joined_ids]
    return render(request, "career_fairs/employer_fairs.html", {
        "open_fairs": open_fairs, "participations": participations,
    })


@employer_required
def join_fair(request, id):
    fair = get_object_or_404(CareerFair, id=id)
    company = get_company(request.user)
    if not fair.open_for_employers:
        messages.error(request, "This fair is not open for employer participation.")
        return redirect("career_fairs:employer_fairs")
    if fair.participations.filter(company=company).exists():
        messages.info(request, "You have already asked to join this fair.")
        return redirect("career_fairs:employer_fairs")

    form = ParticipationForm(request.POST or None, company=company)
    if request.method == "POST" and form.is_valid():
        participation = form.save(commit=False)
        participation.fair, participation.company = fair, company
        participation.save()
        form.save_m2m()
        messages.success(request, "Your request to join has been sent. The Admin will review it.")
        return redirect("career_fairs:employer_fairs")
    return render(request, "career_fairs/participation_form.html", {"fair": fair, "form": form})


@employer_required
def edit_participation(request, id):
    participation = get_object_or_404(FairParticipation.objects.select_related("fair"), id=id,
                                      company__user=request.user)
    if not participation.fair.is_before_fair_date:  # REQ_F070
        messages.error(request, "Fair details can only be changed before the fair date.")
        return redirect("career_fairs:employer_fairs")
    form = ParticipationForm(request.POST or None, instance=participation, company=participation.company)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Your fair details have been updated.")
        return redirect("career_fairs:employer_fairs")
    return render(request, "career_fairs/participation_form.html", {
        "fair": participation.fair, "form": form, "participation": participation,
    })


@employer_required
@require_POST
def withdraw(request, id):
    participation = get_object_or_404(FairParticipation.objects.select_related("fair"), id=id,
                                      company__user=request.user)
    if not participation.fair.is_before_fair_date:  # REQ_F072
        messages.error(request, "You can only withdraw before the fair date.")
    else:
        participation.delete()
        messages.success(request, f"You have withdrawn from {participation.fair.name}.")
    return redirect("career_fairs:employer_fairs")
