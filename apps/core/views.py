"""Home page and the dashboard for each role (REQ_F008)."""
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import redirect, render
from django.utils import timezone

from apps.accounts.services import get_company, get_jobseeker_profile
from apps.ai_tools.models import AISettings
from apps.applications.models import Application, ApplicationStatus
from apps.career_fairs.services import upcoming_fairs
from apps.jobs.models import JobPosting


def home(request):
    if request.user.is_authenticated:
        return redirect("core:dashboard")
    return render(request, "core/home.html", {
        "latest_jobs": JobPosting.objects.visible().select_related("employer").order_by("-published_at")[:6],
        "fairs": upcoming_fairs()[:3],
    })


def _status_counts(applications):
    counts = dict(applications.values_list("status").annotate(n=Count("id")))
    return [(label, counts.get(value, 0), value) for value, label in ApplicationStatus.choices]


@login_required
def dashboard(request):
    """Sends each role to its own dashboard."""
    user = request.user
    if user.is_portal_admin:
        return redirect("administration:dashboard")
    if user.is_employer:
        return employer_dashboard(request)
    return jobseeker_dashboard(request)


def jobseeker_dashboard(request):
    profile = get_jobseeker_profile(request.user)
    applications = Application.objects.filter(applicant=profile)
    return render(request, "core/dashboard_jobseeker.html", {
        "profile": profile,
        "status_counts": _status_counts(applications),
        "recent_applications": applications.select_related("job__employer")[:5],
        "registrations": profile.fair_registrations.select_related("fair")
                                .filter(fair__date__gte=timezone.localdate()).order_by("fair__date"),
        "ai": AISettings.load(),
    })


def employer_dashboard(request):
    company = get_company(request.user)
    applications = Application.objects.filter(job__employer=company)
    return render(request, "core/dashboard_employer.html", {
        "company": company,
        "num_postings": company.job_postings.count(),
        "num_open": company.job_postings.visible().count(),
        "status_counts": _status_counts(applications),
        "recent_applications": applications.select_related("job", "applicant__user")[:5],
        "participations": company.fair_participations.select_related("fair")
                                 .filter(fair__date__gte=timezone.localdate()).order_by("fair__date"),
    })
