"""Module 2 - Job Recruitment: job postings (vacancies)."""
from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from apps.core.choices import FieldOfStudy
from apps.core.skills import parse_skills


class JobType(models.TextChoices):
    FULL_TIME = "full_time", "Full-time"
    PART_TIME = "part_time", "Part-time"
    CONTRACT = "contract", "Contract"
    INTERNSHIP = "internship", "Internship"


class JobStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    PUBLISHED = "published", "Published"
    CLOSED = "closed", "Closed"


class JobPostingQuerySet(models.QuerySet):
    def visible(self):
        """What job seekers may see and apply to: published, not hidden, closing date not passed.

        Used by job search, recommendations and career fair plans (REQ_F030, REQ_F110, REQ_F139).
        """
        return self.filter(status=JobStatus.PUBLISHED, is_hidden=False, closing_date__gte=timezone.localdate())


class JobPosting(models.Model):
    employer = models.ForeignKey("accounts.Company", on_delete=models.CASCADE, related_name="job_postings")
    title = models.CharField(max_length=200)
    description = models.TextField()
    requirements = models.TextField(blank=True)
    skills_required = models.CharField(max_length=500, help_text="Separate skills with commas, e.g. Python, Django, SQL")
    field_of_study = models.CharField(max_length=20, choices=FieldOfStudy.choices)
    job_type = models.CharField(max_length=20, choices=JobType.choices, default=JobType.FULL_TIME)
    location = models.CharField(max_length=150)
    salary_min = models.PositiveIntegerField(null=True, blank=True, help_text="Monthly, in RM (optional)")
    salary_max = models.PositiveIntegerField(null=True, blank=True, help_text="Monthly, in RM (optional)")
    closing_date = models.DateField()
    status = models.CharField(max_length=20, choices=JobStatus.choices, default=JobStatus.DRAFT)
    published_at = models.DateTimeField(null=True, blank=True)

    # Moderation by the Admin (F21). Hidden is separate from status, so "Restore" brings back the old status.
    is_hidden = models.BooleanField(default=False)
    hidden_reason = models.TextField(blank=True)
    hidden_at = models.DateTimeField(null=True, blank=True)
    hidden_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="+")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = JobPostingQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(salary_min__isnull=True) | Q(salary_max__isnull=True) | Q(salary_min__lte=F("salary_max")),
                name="job_salary_min_lte_max",
                violation_error_message="Minimum salary cannot be greater than maximum salary.",
            ),
        ]

    def __str__(self):
        return f"{self.title} ({self.employer.company_name})"

    @property
    def is_expired(self):
        return self.closing_date < timezone.localdate()

    @property
    def is_open(self):
        """Accepting applications: published, not hidden and closing date not passed (REQ_F037)."""
        return self.status == JobStatus.PUBLISHED and not self.is_hidden and not self.is_expired

    @property
    def display_status(self):
        """What the employer and Admin see: Hidden or Expired take priority over the saved status."""
        if self.is_hidden:
            return "Hidden"
        if self.status == JobStatus.PUBLISHED and self.is_expired:
            return "Expired"
        return self.get_status_display()

    @property
    def status_css(self):
        return self.display_status.lower()

    def get_required_skills_set(self):
        return parse_skills(self.skills_required)

    def save(self, *args, **kwargs):
        if self.status == JobStatus.PUBLISHED and self.published_at is None:
            self.published_at = timezone.now()
        super().save(*args, **kwargs)


class SavedJob(models.Model):
    """A vacancy a job seeker saved to come back to (enhancement beyond F01-F22). Private to that job seeker."""

    job_seeker = models.ForeignKey("accounts.JobSeekerProfile", on_delete=models.CASCADE, related_name="saved_jobs")
    job = models.ForeignKey(JobPosting, on_delete=models.CASCADE, related_name="saved_by")
    saved_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-saved_at"]
        constraints = [models.UniqueConstraint(fields=["job_seeker", "job"], name="unique_saved_job")]

    def __str__(self):
        return f"{self.job_seeker} saved {self.job}"
