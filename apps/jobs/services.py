"""Business rules for Module 2."""
from django.db.models import Count, F, Q
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.accounts.models import Company

from .models import JobPosting, JobStatus

# Monthly salary bands (RM) for the Salary range filter; None means no upper limit
SALARY_BANDS = {"below_2000": (0, 1999), "2000_2999": (2000, 2999), "3000_4999": (3000, 4999), "5000_up": (5000, None)}

# Jobs without a salary always go to the bottom of the salary sorts
SORT_ORDER = {
    "recent": F("published_at").desc(), "oldest": F("published_at").asc(),
    "salary_high": F("salary_max").desc(nulls_last=True), "salary_low": F("salary_min").asc(nulls_last=True),
}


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
    if data.get("salary") in SALARY_BANDS:
        jobs = filter_by_salary(jobs, *SALARY_BANDS[data["salary"]])
    return jobs.order_by(SORT_ORDER.get(data.get("sort") or "recent"), "-id")


def filter_by_salary(jobs, low, high):
    """Keep jobs whose salary range overlaps the band. Jobs that give no salary are left out."""
    jobs = jobs.annotate(pay_low=Coalesce("salary_min", "salary_max"), pay_high=Coalesce("salary_max", "salary_min"))
    jobs = jobs.filter(pay_high__gte=low)
    return jobs.filter(pay_low__lte=high) if high is not None else jobs


def can_view_job(user, job):
    """Everyone sees open vacancies. A closed, expired or hidden one is seen only by its employer, the Admin,
    and job seekers who applied for it (so they can still read the vacancy behind their application)."""
    if job.is_open:
        return True
    if not user.is_authenticated:
        return False
    if user.is_job_seeker:
        return job.applications.filter(applicant__user=user).exists()
    return user.is_portal_admin or (user.is_employer and job.employer.user_id == user.id)


def listed_companies():
    """Companies whose profile is filled in, each with num_open_jobs (vacancies open now)."""
    open_jobs = Q(job_postings__status=JobStatus.PUBLISHED, job_postings__is_hidden=False,
                  job_postings__closing_date__gte=timezone.localdate())
    return (Company.objects.exclude(description="").exclude(location="")
            .annotate(num_open_jobs=Count("job_postings", filter=open_jobs, distinct=True)))


def search_companies(data):
    """Companies page filtered by the CompanySearchForm data. Deactivated employers are not listed."""
    companies = listed_companies().filter(user__is_active=True)
    if data.get("q"):
        companies = companies.filter(Q(company_name__icontains=data["q"]) | Q(location__icontains=data["q"]))
    if data.get("industry"):
        companies = companies.filter(industry=data["industry"])
    if data.get("sort") == "vacancies":
        return companies.order_by("-num_open_jobs", "company_name")
    return companies.order_by("company_name")
