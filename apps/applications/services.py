"""Business rules for Module 3: submitting applications and changing their status."""
from django.db import IntegrityError, transaction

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
def change_status(application, new_status, changed_by):
    """Change the status and record it in the history (REQ_F054, REQ_F056). Returns False if nothing changed.

    Only people call this; the AI score never changes a status (REQ_F059).
    """
    if new_status not in ApplicationStatus.values:
        raise ValueError(f"Unknown status: {new_status}")
    if application.status == new_status:
        return False
    ApplicationStatusHistory.objects.create(application=application, old_status=application.status,
                                            new_status=new_status, changed_by=changed_by)
    application.status = new_status
    application.save(update_fields=["status", "updated_at"])
    return True
