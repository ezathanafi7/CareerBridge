"""Views for Module 3 - Application Tracking: job seekers track, employers review."""
from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.services import get_company, get_jobseeker_profile
from apps.core.decorators import employer_required, jobseeker_required
from apps.core.pagination import paginate
from apps.core.skills import skill_overlap
from apps.jobs.models import JobPosting

from .forms import MyApplicationFilterForm, ReceivedFilterForm, StatusUpdateForm
from .models import Application, ApplicationStatus
from .services import change_status, with_new_message_flag

NEEDS_CONFIRMATION = {ApplicationStatus.ACCEPTED, ApplicationStatus.REJECTED}  # REQ_F055


# ---- F09 Track Application Status (job seeker) -------------------------------------------------

def _filter_applications(applications, data, *search_fields):
    """Keyword (over the given fields), status and sort from a filter form's cleaned data."""
    keyword = (data.get("q") or "").strip()
    if keyword:
        query = Q()
        for field in search_fields:
            query |= Q(**{field + "__icontains": keyword})
        applications = applications.filter(query)
    if data.get("job"):
        applications = applications.filter(job=data["job"])
    if data.get("status"):
        applications = applications.filter(status=data["status"])
    # The id breaks ties when two applications were sent at the same moment
    order = {"oldest": ("submitted_at", "id"), "name": ("applicant__user__full_name", "-submitted_at")}
    return applications.order_by(*order.get(data.get("sort"), ("-submitted_at", "-id")))


@jobseeker_required
def my_applications(request):
    """The job seeker's applications, filtered by job or company, status and sort (dashboard cards add ?status=)."""
    profile = get_jobseeker_profile(request.user)
    applications = (Application.objects.filter(applicant=profile)   # only their own (REQ_F049)
                    .select_related("job__employer"))
    form = MyApplicationFilterForm(request.GET)
    data = form.cleaned_data if form.is_valid() else {}
    listed = _filter_applications(applications, data, "job__title", "job__employer__company_name")
    return render(request, "applications/my_applications.html", {
        "form": form, "has_any": applications.exists(),
        "page_obj": paginate(request, with_new_message_flag(listed), 20),
    })


def _current_interview(application, history):
    """The newest interview sent to a shortlisted applicant. After any other status it only stays in the history."""
    if application.status != ApplicationStatus.SHORTLISTED:
        return None
    return next((entry for entry in reversed(history) if entry.has_interview), None)


@jobseeker_required
def application_history(request, id):
    """One application: the latest interview details or message, progress, full history and the vacancy."""
    application = get_object_or_404(Application.objects.select_related("job__employer", "resume"),
                                    id=id, applicant__user=request.user)
    history = list(application.history.all())
    reached = {entry.new_status: entry.changed_at for entry in history}   # when each status was last reached
    interview = _current_interview(application, history)
    message = next((entry for entry in reversed(history) if entry.has_note), None)
    if message and message.has_interview:
        message = None  # shown with the interview, or only in the history when that is no longer planned
    # Opening the page marks the employer's messages as read (the "New message" tag goes away)
    application.seen_by_applicant_at = timezone.now()
    application.save(update_fields=["seen_by_applicant_at"])
    return render(request, "applications/application_history.html", {
        "application": application, "job": application.job, "history": history, "interview": interview, "message": message,
        "shortlisted_at": reached.get(ApplicationStatus.SHORTLISTED),
        "decided_at": reached.get(application.status) if application.status in NEEDS_CONFIRMATION else None,
    })


# ---- F10 Review Applicants and Update Application Status (employer) -----------------------------

@employer_required
def received_applications(request):
    """Every application to this employer's vacancies, filtered by applicant, vacancy and status
    (the dashboard tile links here, and ?status=pending still works)."""
    company = get_company(request.user)
    applications = (Application.objects.filter(job__employer=company)
                    .select_related("job", "applicant__user"))
    form = ReceivedFilterForm(request.GET, company=company)
    data = form.cleaned_data if form.is_valid() else {}
    listed = _filter_applications(applications, data, "applicant__user__full_name", "applicant__user__email")
    return render(request, "applications/received_applications.html", {
        "form": form, "has_any": applications.exists(), "page_obj": paginate(request, listed, 20),
    })


@employer_required
def job_applicants(request, job_id):
    """Applicants for one vacancy, filtered by name or email, status and sort (REQ_F051, REQ_F052)."""
    job = get_object_or_404(JobPosting, id=job_id, employer__user=request.user)  # own vacancies only (REQ_F058)
    applications = job.applications.select_related("applicant__user")
    form = ReceivedFilterForm(request.GET)
    data = form.cleaned_data if form.is_valid() else {}
    listed = _filter_applications(applications, data, "applicant__user__full_name", "applicant__user__email")
    return render(request, "applications/job_applicants.html", {
        "job": job, "form": form, "has_any": applications.exists(), "page_obj": paginate(request, listed, 20),
    })


def _applicant_page(request, application, form):
    history = list(application.history.all())
    return render(request, "applications/applicant_detail.html", {
        "application": application,
        "profile": application.applicant,
        "skill_match": skill_overlap(application.job.skills_required, application.applicant.skills),
        "form": form,
        "history": history, "interview": _current_interview(application, history),
    })


@employer_required
def applicant_detail(request, id):
    """The applicant's profile, cover note and the resume sent with the application (REQ_F053)."""
    application = get_object_or_404(
        Application.objects.select_related("job__employer", "applicant__user", "resume"),
        id=id, job__employer__user=request.user,
    )
    return _applicant_page(request, application, StatusUpdateForm(initial={"status": application.status}))


@employer_required
@require_POST
def update_status(request, id):
    """New status, with optional interview details and a message for the applicant (REQ_F054 - REQ_F056)."""
    application = get_object_or_404(Application.objects.select_related("job__employer", "applicant__user", "resume"),
                                    id=id, job__employer__user=request.user)
    form = StatusUpdateForm(request.POST)
    if not form.is_valid():
        return _applicant_page(request, application, form)   # shows what to fix next to each field

    # Someone (e.g. the same employer in another tab) changed the status after this page was opened:
    # don't overwrite it without the employer seeing the current status first.
    seen_status = request.POST.get("seen_status")
    if seen_status and seen_status != application.status:
        messages.warning(request, f"This application was changed to {application.get_status_display()} after you "
                                  "opened the page. Check the latest status and history, then try again.")
        return redirect("applications:applicant_detail", id=id)

    new_status = form.cleaned_data["status"]
    details = form.details()
    status_changes = new_status != application.status
    if status_changes and new_status in NEEDS_CONFIRMATION and request.POST.get("confirmed") != "yes":
        return render(request, "applications/confirm_status.html", {
            "application": application, "new_status": new_status,
            "new_status_label": ApplicationStatus(new_status).label,
            # carried to the confirm step unchanged, so nothing typed is lost
            "details": {name: request.POST[name] for name in StatusUpdateForm.DETAIL_FIELDS if request.POST.get(name)},
            "seen_status": application.status,
        })

    if change_status(application, new_status, request.user, details):
        sent = " The applicant can see your message." if details else ""
        if status_changes:
            messages.success(request, f"Status changed to {application.get_status_display()}.{sent}")
        else:
            messages.success(request, "Your message was sent to the applicant.")
    else:
        messages.info(request, "The status was already set to that value.")
    return redirect("applications:applicant_detail", id=id)
