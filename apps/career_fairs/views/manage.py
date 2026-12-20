"""F13 Manage Career Fair Events and Agenda, F14 Manage Participating Employers and Registrations (Admin)."""
from django.contrib import messages
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.core.decorators import admin_required

from ..forms import AgendaSessionForm, CareerFairForm, FairFilterForm, ParticipationDecisionForm
from ..models import AgendaSession, CareerFair, FairParticipation, FairStatus, ParticipationStatus
from ..services import decide_participation, registrations_csv, search_fairs


# ---- F13: fairs ---------------------------------------------------------------------------------

@admin_required
def manage_fairs(request):
    form = FairFilterForm(request.GET or None)
    fairs = search_fairs(form.cleaned_data if form.is_valid() else {}).annotate(
        num_registrations=Count("registrations", distinct=True),
        num_pending=Count("participations", filter=Q(participations__status=ParticipationStatus.PENDING),
                          distinct=True),
    )
    return render(request, "career_fairs/manage/fair_list.html", {"fairs": fairs, "form": form})


@admin_required
def create_fair(request):
    form = CareerFairForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        fair = form.save(commit=False)
        fair.created_by = request.user
        fair.save()
        messages.success(request, "Career fair saved as a draft. Add agenda sessions, then publish it.")
        return redirect("career_fairs:manage_fair", id=fair.id)
    return render(request, "career_fairs/manage/fair_form.html", {"form": form})


@admin_required
def manage_fair(request, id):
    """One page for a fair: details, agenda, actions and links to participants and registrations."""
    fair = get_object_or_404(CareerFair, id=id)
    return render(request, "career_fairs/manage/fair_manage.html", {
        "fair": fair, "sessions": fair.sessions.all(),
        "num_registrations": fair.registrations.count(),
        "num_pending": fair.participations.filter(status=ParticipationStatus.PENDING).count(),
    })


@admin_required
def edit_fair(request, id):
    fair = get_object_or_404(CareerFair, id=id)
    form = CareerFairForm(request.POST or None, instance=fair)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Career fair updated.")
        return redirect("career_fairs:manage_fair", id=fair.id)
    return render(request, "career_fairs/manage/fair_form.html", {"form": form, "fair": fair})


@admin_required
@require_POST
def delete_fair(request, id):
    fair = get_object_or_404(CareerFair, id=id)
    if fair.registrations.exists():  # REQ_F075
        messages.error(request, "This fair has registrations, so it cannot be deleted. Cancel it instead.")
        return redirect("career_fairs:manage_fair", id=fair.id)
    fair.delete()
    messages.success(request, "Career fair deleted.")
    return redirect("career_fairs:manage_fairs")


@admin_required
@require_POST
def publish_fair(request, id):
    fair = get_object_or_404(CareerFair, id=id)
    if fair.status != FairStatus.DRAFT:
        messages.info(request, "Only a draft fair can be published.")
    else:
        fair.status = FairStatus.PUBLISHED
        fair.save(update_fields=["status", "updated_at"])
        messages.success(request, f"{fair.name} is now visible to employers and job seekers.")
    return redirect("career_fairs:manage_fair", id=fair.id)


@admin_required
@require_POST
def cancel_fair(request, id):
    fair = get_object_or_404(CareerFair, id=id)
    fair.status = FairStatus.CANCELLED
    fair.save(update_fields=["status", "updated_at"])
    messages.success(request, f"{fair.name} has been cancelled. Registered job seekers and employers will see this.")
    return redirect("career_fairs:manage_fair", id=fair.id)


# ---- F13: agenda sessions ---------------------------------------------------------------------

@admin_required
def session_form(request, fair_id, session_id=None):
    """Add a session (no session_id) or edit one."""
    fair = get_object_or_404(CareerFair, id=fair_id)
    session = get_object_or_404(AgendaSession, id=session_id, fair=fair) if session_id else None
    form = AgendaSessionForm(request.POST or None, instance=session, fair=fair)
    if request.method == "POST" and form.is_valid():
        new_session = form.save(commit=False)
        new_session.fair = fair
        new_session.save()
        fair.save(update_fields=["updated_at"])  # lets saved AI fair plans know the agenda changed
        messages.success(request, "Agenda session saved.")
        return redirect("career_fairs:manage_fair", id=fair.id)
    return render(request, "career_fairs/manage/session_form.html", {"fair": fair, "form": form, "session": session})


@admin_required
@require_POST
def delete_session(request, fair_id, session_id):
    session = get_object_or_404(AgendaSession.objects.select_related("fair"), id=session_id, fair_id=fair_id)
    session.delete()
    session.fair.save(update_fields=["updated_at"])
    messages.success(request, "Agenda session deleted.")
    return redirect("career_fairs:manage_fair", id=fair_id)


# ---- F14: participating employers and registrations ---------------------------------------------

@admin_required
def participants(request, id):
    fair = get_object_or_404(CareerFair, id=id)
    participations = (fair.participations.select_related("company").prefetch_related("linked_vacancies")
                      .order_by("status", "company__company_name"))
    rows = [{"participation": p, "form": ParticipationDecisionForm(
        participation=p, initial={"decision": ParticipationStatus.APPROVED, "booth_number": p.booth_number})}
        for p in participations]
    return render(request, "career_fairs/manage/participants.html", {"fair": fair, "rows": rows})


@admin_required
@require_POST
def decide(request, id):
    participation = get_object_or_404(FairParticipation.objects.select_related("fair", "company"), id=id)
    form = ParticipationDecisionForm(request.POST, participation=participation)
    if form.is_valid():
        decide_participation(participation, form.cleaned_data["decision"], form.cleaned_data["booth_number"])
        messages.success(request, f"{participation.company.company_name}: {participation.get_status_display()}"
                         + (f", booth {participation.booth_number}." if participation.booth_number else "."))
    else:
        errors = "; ".join(error for errors in form.errors.values() for error in errors)
        messages.error(request, f"{participation.company.company_name}: {errors}")
    return redirect("career_fairs:participants", id=participation.fair_id)


@admin_required
def registrations(request, id):
    fair = get_object_or_404(CareerFair, id=id)
    registration_list = fair.registrations.select_related("job_seeker__user")
    return render(request, "career_fairs/manage/registrations.html", {
        "fair": fair, "registrations": registration_list, "total": registration_list.count(),
    })


@admin_required
def export_registrations(request, id):
    return registrations_csv(get_object_or_404(CareerFair, id=id))
