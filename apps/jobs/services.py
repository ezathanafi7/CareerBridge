"""Business rules for Module 2."""
from django.db.models import Q

from .models import JobPosting

SORT_ORDER = {"newest": "-published_at", "closing": "closing_date", "salary": "-salary_max"}


def search_jobs(data):
    """Visible vacancies filtered by the search form's cleaned data."""
    jobs = JobPosting.objects.visible().select_related("employer")
    if data.get("q"):
        keyword = data["q"]
        jobs = jobs.filter(Q(title__icontains=keyword) | Q(skills_required__icontains=keyword)
                           | Q(description__icontains=keyword) | Q(employer__company_name__icontains=keyword))
    if data.get("location"):
        jobs = jobs.filter(location__icontains=data["location"])
    if data.get("job_type"):
        jobs = jobs.filter(job_type=data["job_type"])
    if data.get("field_of_study"):
        jobs = jobs.filter(field_of_study=data["field_of_study"])
    return jobs.order_by(SORT_ORDER.get(data.get("sort") or "newest"), "-id")


def can_view_job(user, job):
    """Everyone sees open vacancies; only the owner and the Admin see drafts, closed, expired or hidden ones."""
    if job.is_open:
        return True
    if not user.is_authenticated:
        return False
    return user.is_portal_admin or (user.is_employer and job.employer.user_id == user.id)
