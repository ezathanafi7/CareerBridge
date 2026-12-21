"""Home page, the dashboard for each role (REQ_F008), and the help, support and policy pages."""
import logging
from collections import Counter
from datetime import date, timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.mail import send_mail
from django.db.models import Count, F
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.accounts.services import get_company, get_jobseeker_profile
from apps.ai_tools.models import AISettings
from apps.applications.models import Application, ApplicationStatusHistory
from apps.applications.services import status_summary, with_new_message_flag
from apps.career_fairs.models import FairStatus
from apps.career_fairs.services import upcoming_fairs
from apps.core.charts import chart_ranges, local_dates, tile
from apps.core.forms import SupportForm
from apps.core.models import SupportRequest, SupportTopic
from apps.core.ratelimit import rate_limit
from apps.jobs.models import JobPosting, JobType


def home(request):
    if request.user.is_authenticated:
        return redirect("core:dashboard")
    return render(request, "core/home.html", {
        "latest_jobs": list(JobPosting.objects.visible().select_related("employer").order_by("-published_at")[:6]),
        "fairs": list(upcoming_fairs()[:3]),
        "job_types": [{"value": value, "label": label} for value, label in JobType.choices],  # "Popular" search links
    })


@login_required
def dashboard(request):
    """Sends each role to its own dashboard."""
    user = request.user
    if user.is_portal_admin:
        return redirect("administration:dashboard")
    if user.is_employer:
        return employer_dashboard(request)
    return jobseeker_dashboard(request)


def profile_checklist(profile):
    """The four things a new job seeker sets up, whether each is done, and where to add it.

    Education level, field of study and skills are what the job recommendations and AI tools need (the same three that
    JobSeekerProfile.is_complete checks); a resume is needed to apply quickly and to analyse it. City and experience
    summary are optional and don't count. When all four are done the dashboard stops showing the setup panel."""
    profile_url = reverse("accounts:profile")
    items = [
        ("Education level", bool(profile.education_level), f"{profile_url}#id_education_level", "Add education level"),
        ("Field of study", bool(profile.field_of_study), f"{profile_url}#id_field_of_study", "Add field of study"),
        ("Skills", bool(profile.get_skills_set()), f"{profile_url}#id_skills", "Add skills"),
        ("Resume (PDF)", profile.profile_resume is not None, f"{profile_url}#id_resume", "Upload resume (PDF)"),
    ]
    done = sum(1 for item in items if item[1])
    return {"items": items, "done": done, "total": len(items), "percent": round(100 * done / len(items)),
            "complete": done == len(items)}


def jobseeker_dashboard(request):
    profile = get_jobseeker_profile(request.user)
    applications = Application.objects.filter(applicant=profile)
    today = timezone.localdate()
    registrations = list(profile.fair_registrations.select_related("fair")
                         .filter(fair__status=FairStatus.PUBLISHED, fair__date__gte=today).order_by("fair__date")[:3])
    for registration in registrations:
        registration.days_left = (registration.fair.date - today).days  # for "Today", "Tomorrow", "In 5 days"
    return render(request, "core/dashboard_jobseeker.html", {
        "profile": profile,
        "checklist": profile_checklist(profile),
        "saved_count": profile.saved_jobs.count(),
        "status_counts": status_summary(applications),
        "recent_applications": with_new_message_flag(applications.select_related("job__employer"))
                               .order_by("-submitted_at")[:3],
        "registrations": registrations,
        "ai": AISettings.load(),
    })


def employer_dashboard(request):
    company = get_company(request.user)
    applications = Application.objects.filter(job__employer=company)
    today = timezone.localdate()
    participations = list(company.fair_participations.select_related("fair")
                          .filter(fair__date__gte=today).order_by("fair__date")[:3])
    for participation in participations:
        participation.days_left = (participation.fair.date - today).days  # for "Today", "Tomorrow", "In 5 days"
    week_ahead = today + timedelta(days=7)
    return render(request, "core/dashboard_employer.html", {
        "company": company,
        "awaiting_review": applications.filter(status="pending").count(),
        "closing_soon": list(company.job_postings.visible().filter(closing_date__lte=week_ahead)
                             .annotate(num_applications=Count("applications")).order_by("closing_date")[:3]),
        "tiles": employer_tiles(company, applications),
        "chart_data": employer_chart_data(company, applications),
        "recent_applications": applications.select_related("job", "applicant__user").order_by("-submitted_at")[:3],
        "participations": participations,
    })


def employer_tiles(company, applications):
    """Job postings, applications received and career fairs joined, each split by status."""
    postings = company.job_postings.all()
    num_all, num_open = postings.count(), postings.visible().count()
    num_draft = postings.filter(status="draft").count()
    by_status = dict(applications.order_by().values_list("status").annotate(n=Count("id")))
    by_request = dict(company.fair_participations.order_by().values_list("status").annotate(n=Count("id")))
    return [
        tile("postings", "Job postings", "jobs:my_postings", [
            ("open", num_open, "#198754"), ("draft", num_draft, "#9a988f"),
            ("closed or expired", num_all - num_open - num_draft, "#212529")]),
        tile("applications", "Applications received", "applications:received", [
            ("pending", by_status.get("pending", 0), "#ffc107"), ("shortlisted", by_status.get("shortlisted", 0), "#0dcaf0"),
            ("accepted", by_status.get("accepted", 0), "#198754"), ("rejected", by_status.get("rejected", 0), "#dc3545")]),
        tile("fairs", "Career fairs joined", "career_fairs:employer_fairs", [
            ("approved", by_request.get("approved", 0), "#198754"), ("pending", by_request.get("pending", 0), "#ffc107"),
            ("rejected", by_request.get("rejected", 0), "#dc3545")]),
    ]


def employer_chart_data(company, applications):
    """Applications received, applications per vacancy, and decisions made, for every time range."""
    received_days = [(timezone.localtime(moment).date(), title)
                     for moment, title in applications.values_list("submitted_at", "job__title")]
    # A decision is a change to Shortlisted, Accepted or Rejected (not a message sent without changing the status)
    decisions = (ApplicationStatusHistory.objects.filter(application__job__employer=company)
                 .exclude(old_status=F("new_status")))
    dates = {"received": [day for day, _ in received_days]}
    for status in ("shortlisted", "accepted", "rejected"):
        dates[status] = local_dates(decisions.filter(new_status=status).values_list("changed_at", flat=True))
    dates["postings"] = local_dates(company.job_postings.values_list("created_at", flat=True))
    dates["fairs"] = local_dates(company.fair_participations.values_list("requested_at", flat=True))

    def per_vacancy(since, today):
        """The vacancies with the most applications in the range (at most 6)."""
        counts = Counter(title for day, title in received_days if since <= day <= today).most_common(6)
        return {"by_vacancy": {"labels": [title for title, _ in counts], "values": [n for _, n in counts]}}

    added = {"postings": ["postings"], "applications": ["received"], "fairs": ["fairs"]}
    return chart_ranges(dates, added, extra=per_vacancy)


# ---- Help, support and policy pages (footer) --------------------------------------------------------------

POLICY_UPDATED = date(2026, 12, 21)  # change this date whenever a policy page's content changes


def info_page(template, **extra):
    """A page that only shows text (About, Help Centre, Privacy Notice, ...)."""

    def view(request):
        return render(request, f"core/pages/{template}.html", {"policy_updated": POLICY_UPDATED, **extra})

    view.__name__ = template
    return view


about = info_page("about")
help_centre = info_page("help")
accessibility = info_page("accessibility")
privacy = info_page("privacy")
terms = info_page("terms")
cookies = info_page("cookies")
ai_processing = info_page("ai_processing")
for_employers = info_page("for_employers")


@rate_limit("support", limit=5, period_seconds=60 * 60)
def contact(request, concern=False):
    """Contact and Support, and Report a concern (the same form with the topic chosen)."""
    user = request.user
    initial = {"topic": SupportTopic.CONCERN if concern else request.GET.get("topic", "")}
    link = request.GET.get("link", "")
    if link.startswith("/") and not link.startswith("//"):
        initial["page_link"] = link
    if user.is_authenticated:
        initial.update(name=user.full_name, email=user.email)
    form = SupportForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        support = SupportRequest.objects.create(user=user if user.is_authenticated else None, **form.cleaned_data)
        notify_support_inbox(request, support)
        return redirect("core:contact_sent")
    return render(request, "core/pages/contact.html", {"form": form, "concern": concern})


def contact_sent(request):
    return render(request, "core/pages/contact_sent.html")


def notify_support_inbox(request, support):
    """Also email the support address, if one is set in .env. A failure doesn't lose the message: it is saved."""
    if not settings.SUPPORT_EMAIL:
        return
    try:
        send_mail(
            subject=f"[CareerBridge support] {support.get_topic_display()}",
            message=f"From: {support.name} <{support.email}>\nTopic: {support.get_topic_display()}\n"
                    f"Page: {support.page_link or '-'}\n\n{support.message}\n\n"
                    "Read and resolve it in CareerBridge: Administration > Support messages.",
            from_email=None, recipient_list=[settings.SUPPORT_EMAIL],
        )
    except Exception:  # noqa: BLE001
        logging.getLogger("careerbridge.email").exception("Support notification email could not be sent.")
