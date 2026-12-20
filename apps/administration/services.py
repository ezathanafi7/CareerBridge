"""Business rules for Module 6 - Administration."""
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.ai_tools.models import AISettingChange, AISettings, FairPlan, ResumeAnalysis, VerifiedResume
from apps.ai_tools.services.providers import ai_service_status
from apps.applications.models import Application
from apps.career_fairs.models import CareerFair, FairParticipation, FairRegistration, FairStatus
from apps.core.charts import chart_ranges, local_dates, tile
from apps.jobs.models import JobPosting


# ---- Admin dashboard (REQ_F123 - REQ_F126) ---------------------------------------------------------

def dashboard_stats():
    """Everything shown on the Admin dashboard: totals split by type or status, and, for each time range,
    the chart series and how many of each thing were added in that range."""
    today = timezone.localdate()
    job_seekers = User.objects.filter(role=Role.JOB_SEEKER)
    employers = User.objects.filter(role=Role.EMPLOYER)
    all_postings = JobPosting.objects.count()
    open_postings = JobPosting.objects.visible().count()
    draft_postings = JobPosting.objects.filter(status="draft").count()
    by_status = {row["status"]: row["n"] for row in Application.objects.values("status").annotate(n=Count("id"))}
    fairs = CareerFair.objects.exclude(status=FairStatus.DRAFT)

    tiles = [
        tile("users", "Users", "administration:users", [
            ("job seekers", job_seekers.count(), "#1b6f7f"), ("employers", employers.count(), "#6cc9d6")]),
        tile("applications", "Applications", "administration:applications", [
            ("pending", by_status.get("pending", 0), "#ffc107"), ("shortlisted", by_status.get("shortlisted", 0), "#0dcaf0"),
            ("accepted", by_status.get("accepted", 0), "#198754"), ("rejected", by_status.get("rejected", 0), "#dc3545")]),
        tile("postings", "Job postings", "administration:postings", [
            ("open", open_postings, "#198754"), ("draft", draft_postings, "#9a988f"),
            ("closed or expired", all_postings - open_postings - draft_postings, "#212529")]),
        tile("fairs", "Career fairs", "career_fairs:manage_fairs", [
            ("upcoming", fairs.filter(status=FairStatus.PUBLISHED, date__gte=today).count(), "#1b6f7f"),
            ("ended", fairs.filter(status=FairStatus.PUBLISHED, date__lt=today).count(), "#9a988f"),
            ("cancelled", fairs.filter(status=FairStatus.CANCELLED).count(), "#dc3545")]),
    ]

    # Every date the charts count, read once (the numbers are small for a university portal)
    dates = {
        "job_seekers": local_dates(job_seekers.values_list("date_joined", flat=True)),
        "employers": local_dates(employers.values_list("date_joined", flat=True)),
        "postings": local_dates(JobPosting.objects.values_list("created_at", flat=True)),
        "applications": local_dates(Application.objects.values_list("submitted_at", flat=True)),
        "fairs": local_dates(fairs.values_list("created_at", flat=True)),
        "fair_seekers": local_dates(FairRegistration.objects.values_list("registered_at", flat=True)),
        "fair_employers": local_dates(FairParticipation.objects.values_list("requested_at", flat=True)),
        "analyses": local_dates(ResumeAnalysis.objects.values_list("created_at", flat=True)),
        "verified": local_dates(VerifiedResume.objects.values_list("created_at", flat=True)),
        "plans": local_dates(FairPlan.objects.values_list("generated_at", flat=True)),
    }
    added = {"users": ["job_seekers", "employers"], "applications": ["applications"],
             "postings": ["postings"], "fairs": ["fairs"]}
    return {"tiles": tiles, "chart_data": chart_ranges(dates, added), "ai_status": ai_service_status()}


USER_SORT_ORDER = {"recent": "-date_joined", "oldest": "date_joined", "name": "full_name"}


def search_users(data):
    users = User.objects.order_by(USER_SORT_ORDER.get(data.get("sort") or "recent"), "id")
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
    order = "created_at" if data.get("sort") == "oldest" else "-created_at"
    postings = JobPosting.objects.select_related("employer").order_by(order)
    if data.get("q"):
        postings = postings.filter(Q(title__icontains=data["q"]) | Q(employer__company_name__icontains=data["q"]))
    if data.get("status") == "hidden":
        postings = postings.filter(is_hidden=True)
    elif data.get("status"):
        postings = postings.filter(status=data["status"], is_hidden=False)
    return postings


def search_applications(data):
    order = "submitted_at" if data.get("sort") == "oldest" else "-submitted_at"
    applications = Application.objects.select_related("applicant__user", "job__employer").order_by(order)
    if data.get("q"):
        q = data["q"]
        applications = applications.filter(Q(applicant__user__full_name__icontains=q) | Q(job__title__icontains=q)
                                           | Q(job__employer__company_name__icontains=q))
    if data.get("status"):
        applications = applications.filter(status=data["status"])
    return applications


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
