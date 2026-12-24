"""Business rules for Module 3: submitting applications and changing their status."""
from django.db import IntegrityError, transaction
from django.db.models import Count, Exists, F, OuterRef, Q

from .models import Application, ApplicationStatus, ApplicationStatusHistory


class AlreadyApplied(Exception):
    """The job seeker already has an application for this vacancy."""


@transaction.atomic
def submit_application(job, profile, resume, cover_note=""):
    """Store a new application as Pending with its first history entry (REQ_F038)."""
    try:
        with transaction.atomic():
            application = Application.objects.create(job=job, applicant=profile, resume=resume,
                                                     cover_note=cover_note.strip())
    except IntegrityError as error:  # two submits at the same moment: the unique rule stops the second
        raise AlreadyApplied from error
    ApplicationStatusHistory.objects.create(application=application, old_status="",
                                            new_status=ApplicationStatus.PENDING, changed_by=profile.user)
    return application


@transaction.atomic
def change_status(application, new_status, changed_by, details=None):
    """Change the status and record it in the history (REQ_F054, REQ_F056). Returns False if nothing changed.

    details: optional interview date, time, location and message for the applicant. With details, an entry is
    recorded even when the status stays the same (for example a new interview time). Interviews are only for shortlisted
    applicants.
    Only people call this; the AI score never changes a status (REQ_F059).
    """
    if new_status not in ApplicationStatus.values:
        raise ValueError(f"Unknown status: {new_status}")
    details = {name: value for name, value in (details or {}).items() if value}
    if new_status != ApplicationStatus.SHORTLISTED and any(name.startswith("interview_") for name in details):
        raise ValueError("Interview details can only be sent to a shortlisted applicant.")
    if application.status == new_status and not details:
        return False
    ApplicationStatusHistory.objects.create(application=application, old_status=application.status,
                                            new_status=new_status, changed_by=changed_by, **details)
    if application.status != new_status:
        application.status = new_status
        application.save(update_fields=["status", "updated_at"])
    return True


# A history entry the employer wrote something on: interview details or a message
HAS_NOTE = ~Q(message="") | Q(interview_date__isnull=False) | ~Q(interview_location="")


def with_new_message_flag(applications):
    """Adds has_new_message: the employer sent details or a message the job seeker has not opened yet."""
    unseen = ApplicationStatusHistory.objects.filter(HAS_NOTE, application=OuterRef("pk")).filter(
        Q(application__seen_by_applicant_at__isnull=True) | Q(changed_at__gt=F("application__seen_by_applicant_at")))
    return applications.annotate(has_new_message=Exists(unseen))


def status_summary(applications):
    """Counts for the status cards: [(label, count, status), ...], starting with All (status "").

    Used by both dashboards and by the filter bar on My Applications.
    """
    counts = dict(applications.order_by().values_list("status").annotate(n=Count("id")))
    return [("All", sum(counts.values()), "")] + [
        (label, counts.get(value, 0), value) for value, label in ApplicationStatus.choices]
