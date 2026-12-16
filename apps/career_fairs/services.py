"""Business rules for Module 4 - Career Fair Management."""
import csv

from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.utils import timezone

from .models import CareerFair, FairRegistration, FairStatus, ParticipationStatus


class RegistrationError(Exception):
    """Shown to the job seeker as the reason they cannot register."""


def upcoming_fairs():
    """Published fairs that have not ended yet (REQ_F061)."""
    today = timezone.localdate()
    return CareerFair.objects.filter(status=FairStatus.PUBLISHED, date__gte=today)


def fairs_open_for_employers():
    """Published fairs before their date (REQ_F067)."""
    return CareerFair.objects.filter(status=FairStatus.PUBLISHED, date__gt=timezone.localdate())


def approved_participants(fair):
    """Approved employers with a booth, shown on the fair page and used by the AI fair plan (REQ_F062, REQ_F116)."""
    return (fair.participations.filter(status=ParticipationStatus.APPROVED).exclude(booth_number="")
            .select_related("company").prefetch_related("linked_vacancies").order_by("booth_number"))


@transaction.atomic
def register_job_seeker(fair, profile):
    """One-step registration (REQ_F063 - REQ_F065). Locks the fair row so two last-seat requests cannot both win."""
    fair = CareerFair.objects.select_for_update().get(pk=fair.pk)
    if fair.registrations.filter(job_seeker=profile).exists():
        raise RegistrationError("You are already registered for this fair.")
    if fair.status != FairStatus.PUBLISHED:
        raise RegistrationError("This fair is not open for registration.")
    if timezone.localdate() > fair.registration_deadline:
        raise RegistrationError("The registration deadline for this fair has passed.")
    if fair.capacity is not None and fair.registrations.count() >= fair.capacity:
        raise RegistrationError("This fair is full.")
    try:
        with transaction.atomic():
            return FairRegistration.objects.create(fair=fair, job_seeker=profile)
    except IntegrityError as error:
        raise RegistrationError("You are already registered for this fair.") from error


def decide_participation(participation, decision, booth_number=""):
    """Approve with a booth number, or reject (the booth number is then cleared)."""
    participation.status = decision
    participation.booth_number = booth_number if decision == ParticipationStatus.APPROVED else ""
    participation.decided_at = timezone.now()
    participation.save(update_fields=["status", "booth_number", "decided_at"])


def registrations_csv(fair):
    """REQ_F085: the registration list as a CSV download."""
    response = HttpResponse(content_type="text/csv")
    filename = f"registrations-fair-{fair.id}.csv"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.write("﻿")  # so Excel opens UTF-8 names correctly
    writer = csv.writer(response)
    writer.writerow(["No.", "Full name", "Email", "Phone", "Institution", "Field of study", "Registered at"])
    registrations = fair.registrations.select_related("job_seeker__user")
    for number, registration in enumerate(registrations, start=1):
        profile = registration.job_seeker
        writer.writerow([number, profile.user.full_name, profile.user.email, profile.phone, profile.institution,
                         profile.get_field_of_study_display() if profile.field_of_study else "",
                         timezone.localtime(registration.registered_at).strftime("%Y-%m-%d %H:%M")])
    return response
