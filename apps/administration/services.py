"""Business rules for Module 6 - Administration."""
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.ai_tools.models import AISettingChange, AISettings, FairPlan, ResumeAnalysis, VerifiedResume
from apps.ai_tools.services.providers import ai_service_status
from apps.applications.models import Application
from apps.career_fairs.models import CareerFair, FairStatus, ParticipationStatus
from apps.jobs.models import JobPosting


def dashboard_stats():
    """Everything shown on the Admin dashboard (REQ_F123 - REQ_F126)."""
    fairs = (CareerFair.objects.exclude(status=FairStatus.DRAFT)
             .annotate(num_registered=Count("registrations", distinct=True),
                       num_employers=Count("participations",
                                           filter=Q(participations__status=ParticipationStatus.APPROVED),
                                           distinct=True))
             .order_by("-date")[:10])
    return {
        "totals": {
            "job_seekers": User.objects.filter(role=Role.JOB_SEEKER).count(),
            "employers": User.objects.filter(role=Role.EMPLOYER).count(),
            "open_postings": JobPosting.objects.visible().count(),
            "applications": Application.objects.count(),
        },
        "fairs": fairs,
        "ai_counts": {
            "analyses": ResumeAnalysis.objects.count(),
            "verified_resumes": VerifiedResume.objects.count(),
            "fair_plans": FairPlan.objects.count(),
        },
        "ai_status": ai_service_status(),
    }


def search_users(data):
    users = User.objects.order_by("-date_joined")
    if data.get("q"):
        users = users.filter(Q(full_name__icontains=data["q"]) | Q(email__icontains=data["q"]))
    if data.get("role"):
        users = users.filter(role=data["role"])
    if data.get("status") == "active":
        users = users.filter(is_active=True)
    elif data.get("status") == "deactivated":
        users = users.filter(is_active=False)
    return users


@transaction.atomic
def delete_account(account):
    """REQ_F133. A job seeker's applications go first: they protect the resumes they were sent with."""
    if account.is_job_seeker:
        Application.objects.filter(applicant__user=account).delete()
    account.delete()


def search_postings(data):
    postings = JobPosting.objects.select_related("employer").order_by("-created_at")
    if data.get("q"):
        postings = postings.filter(Q(title__icontains=data["q"]) | Q(employer__company_name__icontains=data["q"]))
    if data.get("status") == "hidden":
        postings = postings.filter(is_hidden=True)
    elif data.get("status"):
        postings = postings.filter(status=data["status"], is_hidden=False)
    return postings


def hide_posting(posting, reason, admin):
    posting.is_hidden, posting.hidden_reason = True, reason.strip()
    posting.hidden_at, posting.hidden_by = timezone.now(), admin
    posting.save(update_fields=["is_hidden", "hidden_reason", "hidden_at", "hidden_by", "updated_at"])


def restore_posting(posting):
    posting.is_hidden, posting.hidden_reason, posting.hidden_at, posting.hidden_by = False, "", None, None
    posting.save(update_fields=["is_hidden", "hidden_reason", "hidden_at", "hidden_by", "updated_at"])


def _display(value):
    if isinstance(value, bool):
        return "Enabled" if value else "Disabled"
    return str(value)


@transaction.atomic
def save_ai_settings(form, admin):
    """Save the settings and log each changed value (REQ_F144). Returns the number of changes."""
    old = AISettings.load()
    changes = [AISettingChange(changed_by=admin, setting=str(AISettings._meta.get_field(name).verbose_name),
                               old_value=_display(getattr(old, name)), new_value=_display(form.cleaned_data[name]))
               for name in AISettings.TRACKED_FIELDS if getattr(old, name) != form.cleaned_data[name]]
    form.save()
    AISettingChange.objects.bulk_create(changes)
    return len(changes)
