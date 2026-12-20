"""F12 Join Career Fair and Provide Fair Details (employers)."""
from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.services import get_company
from apps.core.decorators import employer_required

from ..forms import EmployerFairFilterForm, ParticipationFilterForm, ParticipationForm
from ..models import CareerFair, FairParticipation
from ..services import LATEST_FIRST, SOONEST_FIRST, fairs_open_for_employers, filter_by_mode


@employer_required
def employer_open_fairs(request):
    """Career fairs open for employers, filtered; fairs this employer already asked to join are marked (REQ_F067)."""
    company = get_company(request.user)
    joined = {p.fair_id: p for p in company.fair_participations.all()}
    form = EmployerFairFilterForm(request.GET)
    data = form.cleaned_data if form.is_valid() else {}
    fairs = fairs_open_for_employers()
    keyword = (data.get("q") or "").strip()
    if keyword:
        fairs = fairs.filter(Q(name__icontains=keyword) | Q(venue__icontains=keyword))
    fairs = filter_by_mode(fairs, data.get("mode"))
    if data.get("show") == "joined":
        fairs = fairs.filter(id__in=joined)
    elif data.get("show") == "not_joined":
        fairs = fairs.exclude(id__in=joined)
    fairs = list(fairs.order_by(*(LATEST_FIRST if data.get("sort") == "latest" else SOONEST_FIRST)))
    for fair in fairs:
        fair.my_participation = joined.get(fair.id)
    return render(request, "career_fairs/employer_open_fairs.html", {
        "form": form, "fairs": fairs, "has_any": fairs_open_for_employers().exists(),
    })


@employer_required
def employer_fairs(request):
    """My participation: this employer's requests with status, booth and fair details, filtered (REQ_F071)."""
    company = get_company(request.user)
    today = timezone.localdate()
    participations = company.fair_participations.select_related("fair")
    has_any = participations.exists()
    form = ParticipationFilterForm(request.GET)
    data = form.cleaned_data if form.is_valid() else {}
    keyword = (data.get("q") or "").strip()
    if keyword:
        participations = participations.filter(Q(fair__name__icontains=keyword) | Q(fair__venue__icontains=keyword))
    if data.get("status"):
        participations = participations.filter(status=data["status"])
    if data.get("when") == "upcoming":
        participations = participations.filter(fair__date__gte=today)
    elif data.get("when") == "past":
        participations = participations.filter(fair__date__lt=today)
    participations = list(participations)
    for participation in participations:
        participation.days_left = (participation.fair.date - today).days  # for "In 5 days" or "Ended"
    if data.get("sort") == "latest":
        participations.sort(key=lambda p: (p.fair.date, p.fair.start_time), reverse=True)
    else:   # Soonest first: upcoming fairs (soonest at the top), then past fairs (most recent first)
        participations.sort(key=lambda p: (p.days_left < 0, abs(p.days_left)))
    return render(request, "career_fairs/employer_fairs.html", {
        "form": form, "participations": participations, "has_any": has_any,
    })


@employer_required
def join_fair(request, id):
    fair = get_object_or_404(CareerFair, id=id)
    company = get_company(request.user)
    if not fair.open_for_employers:
        messages.error(request, "This fair is not open for employer participation.")
        return redirect("career_fairs:employer_open")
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
