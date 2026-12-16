"""F11 Register for Career Fair (job seekers). The fair list and details are also open to visitors and employers."""
from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.services import get_jobseeker_profile
from apps.core.decorators import jobseeker_required

from ..models import CareerFair, FairRegistration, FairStatus
from ..services import RegistrationError, approved_participants, register_job_seeker, upcoming_fairs


def fair_list(request):
    return render(request, "career_fairs/fair_list.html", {"fairs": upcoming_fairs()})


def fair_detail(request, id):
    fair = get_object_or_404(CareerFair, id=id)
    user = request.user
    if fair.status == FairStatus.DRAFT and not (user.is_authenticated and user.is_portal_admin):
        raise Http404
    context = {"fair": fair, "participants": approved_participants(fair), "sessions": fair.sessions.all()}
    if user.is_authenticated and user.is_job_seeker:
        context["registration"] = fair.registrations.filter(job_seeker__user=user).first()
    elif user.is_authenticated and user.is_employer:
        context["participation"] = fair.participations.filter(company__user=user).first()
    return render(request, "career_fairs/fair_detail.html", context)


@jobseeker_required
@require_POST
def register(request, id):
    fair = get_object_or_404(CareerFair, id=id)
    try:
        register_job_seeker(fair, get_jobseeker_profile(request.user))
    except RegistrationError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"You are registered for {fair.name}.")
    return redirect("career_fairs:detail", id=fair.id)


@jobseeker_required
def my_registrations(request):
    registrations = FairRegistration.objects.filter(job_seeker__user=request.user).select_related("fair")
    return render(request, "career_fairs/my_registrations.html", {"registrations": registrations})


@jobseeker_required
@require_POST
def cancel_registration(request, id):
    registration = get_object_or_404(FairRegistration.objects.select_related("fair"),
                                     id=id, job_seeker__user=request.user)
    if not registration.fair.is_before_fair_date:  # REQ_F066
        messages.error(request, "A registration can only be cancelled before the fair date.")
    else:
        registration.delete()
        messages.success(request, f"Your registration for {registration.fair.name} has been cancelled.")
    return redirect("career_fairs:my_registrations")
