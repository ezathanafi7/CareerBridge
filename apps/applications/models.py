"""Module 3 - Application Tracking: applications and their status history."""
from django.conf import settings
from django.db import models


class ApplicationStatus(models.TextChoices):
    """The four statuses of an application (REQ_F047)."""

    PENDING = "pending", "Pending"
    SHORTLISTED = "shortlisted", "Shortlisted"
    ACCEPTED = "accepted", "Accepted"
    REJECTED = "rejected", "Rejected"


class Application(models.Model):
    job = models.ForeignKey("jobs.JobPosting", on_delete=models.CASCADE, related_name="applications")
    applicant = models.ForeignKey("accounts.JobSeekerProfile", on_delete=models.CASCADE, related_name="applications")
    # PROTECT: a resume sent with an application can never be deleted (REQ_F053)
    resume = models.ForeignKey("accounts.Resume", on_delete=models.PROTECT, related_name="applications")
    cover_note = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=ApplicationStatus.choices, default=ApplicationStatus.PENDING)
    submitted_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    # When the job seeker last opened this application; newer employer messages show a "New message" tag
    seen_by_applicant_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-submitted_at"]
        constraints = [
            models.UniqueConstraint(  # one application per job seeker per vacancy (REQ_F036)
                fields=["job", "applicant"], name="unique_application_per_job",
                violation_error_message="You have already applied for this vacancy.",
            ),
        ]

    def __str__(self):
        return f"{self.applicant} -> {self.job.title}"


class ApplicationStatusHistory(models.Model):
    """Every status change: old status, new status, who changed it and when (REQ_F048, REQ_F056)."""

    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="history")
    old_status = models.CharField(max_length=20, choices=ApplicationStatus.choices, blank=True)
    new_status = models.CharField(max_length=20, choices=ApplicationStatus.choices)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    changed_at = models.DateTimeField(auto_now_add=True)
    # Optional details the employer sends with the change, e.g. an interview when shortlisting
    interview_date = models.DateField(null=True, blank=True)
    interview_time = models.TimeField(null=True, blank=True)
    interview_location = models.CharField(max_length=255, blank=True)
    message = models.TextField(max_length=500, blank=True)

    class Meta:
        ordering = ["changed_at", "id"]
        verbose_name_plural = "Application status history"

    def __str__(self):
        return f"{self.application}: {self.old_status or 'new'} -> {self.new_status}"

    @property
    def has_interview(self):
        return bool(self.interview_date or self.interview_location)

    @property
    def has_note(self):
        """True when the employer sent interview details or a message with this change."""
        return self.has_interview or bool(self.message)
