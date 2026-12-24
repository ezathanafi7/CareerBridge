"""Views for Module 2 - Job Recruitment: search and view jobs, apply, and manage job postings."""
from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.services import get_company, get_jobseeker_profile, save_resume
from apps.ai_tools.models import AISettings
from apps.ai_tools.services.recommendations import has_enough_information, saved_recommendations, update_state
from apps.applications.forms import ApplyForm
from apps.applications.models import Application
from apps.applications.services import AlreadyApplied, submit_application
from apps.core.decorators import employer_required, jobseeker_required
from apps.core.pagination import paginate
from apps.core.skills import skill_overlap

from .forms import JobPostingForm, JobSearchForm, PostingFilterForm
from .models import JobPosting, JobStatus, SavedJob
from .services import can_view_job, search_jobs


# ---- F06 Search and View Jobs ------------------------------------------------------------------

def job_list(request):
    form = JobSearchForm(request.GET or None)
    form.is_valid()  # invalid filters are simply ignored: cleaned_data keeps only the valid ones
    jobs = search_jobs(form.cleaned_data if form.is_bound else {})
    page_obj = paginate(request, jobs, per_page=12)
    return render(request, "jobs/job_list.html", {
        "form": form, "page_obj": page_obj, "teaser": recommendation_teaser(request, form, page_obj),
        "chips": form.active_filters() if form.is_bound else [], "saved_ids": saved_job_ids(request.user),
    })


def recommendation_teaser(request, form, page_obj):
    """The Recommended for you section on Find jobs (F17 preview): job seekers only, first page, not while searching.

    Returns None (no section) or a dict for jobs/_recommended_teaser.html.
    """
    user = request.user
    if not (user.is_authenticated and user.is_job_seeker) or form.is_searching() or page_obj.number != 1:
        return None
    if not AISettings.load().recommendation_enabled:
        return None
    profile = get_jobseeker_profile(user)
    if not has_enough_information(profile):
        return {"needs_profile": True}
    return {"saved": saved_recommendations(profile), "update_state": update_state(profile)}


def job_detail(request, id):
    job = get_object_or_404(JobPosting.objects.select_related("employer"), id=id)
    if not can_view_job(request.user, job):
        raise Http404
    back = request.GET.get("back", "")
    context = {
        "job": job,
        # "Back to results" keeps the search, filters, sort and page the job seeker came from
        "back_url": back if back.startswith("/") and not back.startswith("//") else reverse("jobs:list"),
        "days_left": (job.closing_date - timezone.localdate()).days,
    }
    if request.user.is_authenticated and request.user.is_job_seeker:
        profile = get_jobseeker_profile(request.user)
        context["skill_match"] = skill_overlap(job.skills_required, profile.skills)
        context["application"] = Application.objects.filter(job=job, applicant=profile).first()
        context["profile"] = profile
        context["profile_resume"] = profile.profile_resume
        context["is_saved"] = SavedJob.objects.filter(job_seeker=profile, job=job).exists()
        context["analysis_enabled"] = AISettings.load().analysis_enabled
        context["last_analysis"] = profile.analyses.filter(job=job).first()
        context["ai_provider"] = settings.AI_PROVIDER
    return render(request, "jobs/job_detail.html", context)


# ---- F07 Apply for Job ---------------------------------------------------------------------------

@jobseeker_required
def apply(request, id):
    job = get_object_or_404(JobPosting.objects.select_related("employer"), id=id)
    if not job.is_open:  # REQ_F037
        messages.error(request, "This vacancy is no longer accepting applications.")
        return redirect("jobs:list")

    profile = get_jobseeker_profile(request.user)
    if Application.objects.filter(job=job, applicant=profile).exists():  # REQ_F036
        messages.info(request, "You have already applied for this vacancy.")
        return redirect("jobs:detail", id=job.id)

    profile_resume = profile.profile_resume
    form = ApplyForm(request.POST or None, request.FILES or None, profile_resume=profile_resume)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                if form.cleaned_data["resume_choice"] == ApplyForm.UPLOAD:
                    resume = save_resume(profile, form.cleaned_data["new_resume"], make_profile_resume=False)
                else:
                    resume = profile_resume
                submit_application(job, profile, resume, form.cleaned_data["cover_note"])
        except AlreadyApplied:
            messages.info(request, "You have already applied for this vacancy.")
            return redirect("jobs:detail", id=job.id)
        messages.success(request, f"Your application for {job.title} has been submitted. Its status is Pending.")
        return redirect("applications:my_applications")

    return render(request, "jobs/apply.html", {
        "job": job, "form": form, "profile_resume": profile_resume,
        "analysis_enabled": AISettings.load().analysis_enabled,
    })


# ---- F08 Manage Job Postings -----------------------------------------------------------------

@employer_required
def my_postings(request):
    """The employer's own vacancies with status and number of applications (REQ_F045, REQ_F050).
    The filter form narrows them by keyword (title or location) and status, sorted Most recent / Least recent."""
    company = get_company(request.user)
    jobs = company.job_postings.annotate(num_applications=Count("applications"))
    has_any = jobs.exists()
    form = PostingFilterForm(request.GET)
    data = form.cleaned_data if form.is_valid() else {}
    keyword = data.get("q", "").strip()
    if keyword:
        jobs = jobs.filter(Q(title__icontains=keyword) | Q(location__icontains=keyword))
    if data.get("status"):
        jobs = jobs.filter(status=data["status"])
    # The id breaks ties when two vacancies were saved at the same moment
    jobs = jobs.order_by(*(("created_at", "id") if data.get("sort") == "oldest" else ("-created_at", "-id")))
    return render(request, "jobs/my_postings.html", {
        "company": company, "form": form, "has_any": has_any, "page_obj": paginate(request, jobs, 20),
    })


def preview_job(form, company):
    """The vacancy as job seekers would see it, built from the form without saving anything."""
    job = JobPosting(employer=company, **{name: form.cleaned_data[name] for name in form.Meta.fields})
    return job


@employer_required
def create_posting(request):
    company = get_company(request.user)
    if not company.is_complete:
        messages.warning(request, "Please complete your company profile (description, contact email and "
                                  "location) before posting a vacancy.")
        return redirect("accounts:company")
    form = JobPostingForm(request.POST or None)
    if request.method == "POST" and "preview" in request.POST and form.is_valid():
        return render(request, "jobs/posting_form.html", {"form": form, "preview": preview_job(form, company)})
    if request.method == "POST" and form.is_valid():
        job = form.save(commit=False)
        job.employer = company
        job.save()
        messages.success(request, "Vacancy published." if job.status == JobStatus.PUBLISHED else "Vacancy saved as a draft.")
        return redirect("jobs:my_postings")
    return render(request, "jobs/posting_form.html", {"form": form})


@employer_required
def edit_posting(request, id):
    # Only finds the vacancy if it belongs to this employer; anyone else gets 404 (REQ_F042)
    job = get_object_or_404(JobPosting, id=id, employer__user=request.user)
    form = JobPostingForm(request.POST or None, instance=job)
    if request.method == "POST" and "preview" in request.POST and form.is_valid():
        return render(request, "jobs/posting_form.html", {"form": form, "job": job, "preview": preview_job(form, job.employer)})
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Vacancy updated.")
        return redirect("jobs:my_postings")
    return render(request, "jobs/posting_form.html", {"form": form, "job": job})


@employer_required
@require_POST
def close_posting(request, id):
    """REQ_F043: a closed vacancy stays visible to the employer but accepts no applications."""
    job = get_object_or_404(JobPosting, id=id, employer__user=request.user)
    job.status = JobStatus.CLOSED
    job.save(update_fields=["status", "updated_at"])
    messages.success(request, f"{job.title} is now closed.")
    return redirect("jobs:my_postings")


@employer_required
@require_POST
def delete_posting(request, id):
    """REQ_F044: only vacancies without applications can be deleted."""
    job = get_object_or_404(JobPosting, id=id, employer__user=request.user)
    if job.applications.exists():
        messages.error(request, "This vacancy has applications, so it cannot be deleted. Close it instead.")
    else:
        job.delete()
        messages.success(request, "Vacancy deleted.")
    return redirect("jobs:my_postings")


# ---- Saved jobs (enhancement beyond F01-F22) ----------------------------------------------------------

def saved_job_ids(user):
    """Ids of the vacancies this user saved (an empty set for everyone but job seekers), for the Save buttons."""
    if not (user.is_authenticated and user.is_job_seeker):
        return set()
    return set(SavedJob.objects.filter(job_seeker__user=user).values_list("job_id", flat=True))


def safe_next(request, default):
    next_url = request.POST.get("next") or request.GET.get("next") or ""
    if next_url.startswith("/") and not next_url.startswith("//"):
        return next_url
    return default


@require_POST
@jobseeker_required
def toggle_saved(request, id):
    """Save or unsave a vacancy. A normal form POST, so it works without JavaScript."""
    profile = get_jobseeker_profile(request.user)
    job = get_object_or_404(JobPosting, id=id)
    saved = SavedJob.objects.filter(job_seeker=profile, job=job)
    if saved.exists():
        saved.delete()
        messages.success(request, f"Removed {job.title} from your saved jobs.")
    elif job.is_open:
        SavedJob.objects.get_or_create(job_seeker=profile, job=job)  # get_or_create: a double click saves it once
        messages.success(request, f"Saved {job.title}. Find it under Jobs > Saved jobs.")
    else:
        messages.error(request, "This vacancy is closed, so it can't be saved.")
    return redirect(safe_next(request, reverse("jobs:detail", args=[job.id])))


@jobseeker_required
def saved_jobs(request):
    profile = get_jobseeker_profile(request.user)
    items = list(SavedJob.objects.filter(job_seeker=profile).select_related("job__employer"))
    applied = set(Application.objects.filter(applicant=profile).values_list("job_id", flat=True))
    for item in items:
        item.applied = item.job_id in applied
    return render(request, "jobs/saved_jobs.html", {"items": items})
