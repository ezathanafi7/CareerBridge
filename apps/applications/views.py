"""Views for Module 3 - Application Tracking: job seekers track, employers review."""
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.services import get_jobseeker_profile
from apps.core.decorators import employer_required, jobseeker_required
from apps.core.pagination import paginate
from apps.core.skills import skill_overlap
from apps.jobs.models import JobPosting

from .forms import ApplicantFilterForm, StatusUpdateForm
from .models import Application, ApplicationStatus
from .services import change_status

NEEDS_CONFIRMATION = {ApplicationStatus.ACCEPTED, ApplicationStatus.REJECTED}  # REQ_F055


# ---- F09 Track Application Status (job seeker) -------------------------------------------------

@jobseeker_required
def my_applications(request):
    profile = get_jobseeker_profile(request.user)
    applications = (Application.objects.filter(applicant=profile)   # only their own (REQ_F049)
                    .select_related("job__employer"))
    return render(request, "applications/my_applications.html", {"page_obj": paginate(request, applications, 20)})


@jobseeker_required
def application_history(request, id):
    application = get_object_or_404(Application.objects.select_related("job__employer"),
                                    id=id, applicant__user=request.user)
    return render(request, "applications/application_history.html", {
        "application": application, "history": application.history.all(),
    })


# ---- F10 Review Applicants and Update Application Status (employer) -----------------------------

@employer_required
def job_applicants(request, job_id):
    job = get_object_or_404(JobPosting, id=job_id, employer__user=request.user)  # own vacancies only (REQ_F058)
    form = ApplicantFilterForm(request.GET or None)
    applications = job.applications.select_related("applicant__user")
    if form.is_valid() and form.cleaned_data["status"]:
        applications = applications.filter(status=form.cleaned_data["status"])  # REQ_F052
    return render(request, "applications/job_applicants.html", {
        "job": job, "form": form, "page_obj": paginate(request, applications, 20),
        "total": job.applications.count(),
    })


@employer_required
def applicant_detail(request, id):
    """The applicant's profile, cover note and the resume sent with the application (REQ_F053)."""
    application = get_object_or_404(
        Application.objects.select_related("job", "applicant__user", "resume"),
        id=id, job__employer__user=request.user,
    )
    return render(request, "applications/applicant_detail.html", {
        "application": application,
        "profile": application.applicant,
        "skill_match": skill_overlap(application.job.skills_required, application.applicant.skills),
        "form": StatusUpdateForm(initial={"status": application.status}),
        "history": application.history.select_related("changed_by"),
    })


@employer_required
@require_POST
def update_status(request, id):
    application = get_object_or_404(Application.objects.select_related("job", "applicant__user"),
                                    id=id, job__employer__user=request.user)
    form = StatusUpdateForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Choose a valid status.")
        return redirect("applications:applicant_detail", id=id)

    new_status = form.cleaned_data["status"]
    if new_status in NEEDS_CONFIRMATION and request.POST.get("confirmed") != "yes":
        return render(request, "applications/confirm_status.html", {
            "application": application, "new_status": new_status,
            "new_status_label": ApplicationStatus(new_status).label,
        })

    if change_status(application, new_status, request.user):
        messages.success(request, f"Status changed to {application.get_status_display()}.")
    else:
        messages.info(request, "The status was already set to that value.")
    return redirect("applications:applicant_detail", id=id)
