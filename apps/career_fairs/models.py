"""Module 4 - Career Fair Management: fairs, agenda sessions, employer participation, job seeker registration."""
from datetime import datetime

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.core.choices import FieldOfStudy


class FairStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    PUBLISHED = "published", "Published"
    CANCELLED = "cancelled", "Cancelled"


class CareerFair(models.Model):
    name = models.CharField(max_length=200)
    description = models.TextField()
    date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    venue = models.CharField(max_length=255, blank=True)
    virtual_link = models.URLField(blank=True, help_text="For virtual or hybrid fairs.")
    registration_deadline = models.DateField(help_text="Must be before the fair date.")
    capacity = models.PositiveIntegerField(null=True, blank=True, help_text="Leave empty for no limit.")
    status = models.CharField(max_length=20, choices=FairStatus.choices, default=FairStatus.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["date", "start_time"]
        constraints = [
            models.CheckConstraint(condition=Q(end_time__gt=models.F("start_time")), name="fair_end_after_start",
                                   violation_error_message="The end time must be after the start time."),
            models.CheckConstraint(condition=Q(registration_deadline__lt=models.F("date")),
                                   name="fair_deadline_before_date",
                                   violation_error_message="The registration deadline must be before the fair date."),
        ]

    def __str__(self):
        return self.name

    # --- dates and times ---
    @property
    def starts_at(self):
        return timezone.make_aware(datetime.combine(self.date, self.start_time))

    @property
    def ends_at(self):
        return timezone.make_aware(datetime.combine(self.date, self.end_time))

    @property
    def has_ended(self):
        return timezone.now() > self.ends_at

    @property
    def is_before_fair_date(self):
        """Registrations and participation can be changed until the fair date (REQ_F066, REQ_F070)."""
        return timezone.localdate() < self.date

    @property
    def mode(self):
        if self.venue and self.virtual_link:
            return "Hybrid"
        return "Virtual" if self.virtual_link else "On-site"

    # --- status shown to people ---
    @property
    def display_status(self):
        if self.status != FairStatus.PUBLISHED:
            return self.get_status_display()
        now = timezone.now()
        if now < self.starts_at:
            return "Upcoming"
        return "Ongoing" if now <= self.ends_at else "Completed"

    @property
    def status_css(self):
        return self.display_status.lower()

    # --- registration rules (REQ_F065) ---
    @property
    def registered_count(self):
        return self.registrations.count()

    @property
    def spots_left(self):
        if self.capacity is None:
            return None
        return max(self.capacity - self.registered_count, 0)

    @property
    def registration_open(self):
        return (self.status == FairStatus.PUBLISHED and timezone.localdate() <= self.registration_deadline
                and (self.capacity is None or self.spots_left > 0))

    @property
    def open_for_employers(self):
        return self.status == FairStatus.PUBLISHED and self.is_before_fair_date


class SessionType(models.TextChoices):
    TALK = "talk", "Talk"
    WORKSHOP = "workshop", "Workshop"
    PANEL = "panel", "Panel"
    RESUME_CLINIC = "resume_clinic", "Resume clinic"


class AgendaSession(models.Model):
    """A talk, workshop, panel or resume clinic during a fair (REQ_F076)."""

    fair = models.ForeignKey(CareerFair, on_delete=models.CASCADE, related_name="sessions")
    title = models.CharField(max_length=200)
    session_type = models.CharField(max_length=20, choices=SessionType.choices, default=SessionType.TALK)
    speaker = models.CharField(max_length=150, blank=True)
    start_time = models.TimeField()
    end_time = models.TimeField()
    location = models.CharField(max_length=150, blank=True)
    topics = models.CharField(max_length=300, blank=True, help_text="Topics or skills covered, separated by commas.")

    class Meta:
        ordering = ["start_time", "id"]
        constraints = [
            models.CheckConstraint(condition=Q(end_time__gt=models.F("start_time")), name="session_end_after_start",
                                   violation_error_message="The session must end after it starts."),
        ]

    def __str__(self):
        return f"{self.title} ({self.start_time:%H:%M})"


class BoothPurpose(models.TextChoices):
    HIRING = "hiring", "Hiring"
    INTERNSHIPS = "internships", "Internships"
    GRADUATE = "graduate_programme", "Graduate programme"
    SHOWCASE = "showcase", "Company showcase"


class ParticipationStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


class FairParticipation(models.Model):
    """An employer's request to join a fair, with their fair details (REQ_F068, REQ_F069)."""

    fair = models.ForeignKey(CareerFair, on_delete=models.CASCADE, related_name="participations")
    company = models.ForeignKey("accounts.Company", on_delete=models.CASCADE, related_name="fair_participations")
    booth_purpose = models.CharField(max_length=30, choices=BoothPurpose.choices)
    roles_offered = models.CharField(max_length=300, blank=True, help_text="e.g. Software Engineer, Data Analyst")
    required_skills = models.CharField(max_length=500, blank=True, help_text="Separate skills with commas.")
    field_of_study = models.CharField(max_length=20, choices=FieldOfStudy.choices, blank=True)
    linked_vacancies = models.ManyToManyField("jobs.JobPosting", blank=True, related_name="fair_participations")
    status = models.CharField(max_length=20, choices=ParticipationStatus.choices, default=ParticipationStatus.PENDING)
    booth_number = models.CharField(max_length=20, blank=True)
    requested_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["fair", "company__company_name"]
        constraints = [
            models.UniqueConstraint(fields=["fair", "company"], name="unique_fair_participation"),
            models.UniqueConstraint(  # a booth number is used only once per fair (REQ_F082)
                fields=["fair", "booth_number"], condition=~Q(booth_number=""), name="unique_booth_per_fair",
                violation_error_message="This booth number is already assigned in this fair.",
            ),
        ]

    def __str__(self):
        return f"{self.company} @ {self.fair}"

    @property
    def is_complete(self):
        """Has all the fair details job seekers and the AI need (REQ_F083, REQ_F121)."""
        purpose_needs_roles = self.booth_purpose != BoothPurpose.SHOWCASE
        return bool(self.booth_purpose and self.required_skills and self.field_of_study
                    and (self.roles_offered or not purpose_needs_roles))


class FairRegistration(models.Model):
    """A job seeker registered for a fair (REQ_F063)."""

    fair = models.ForeignKey(CareerFair, on_delete=models.CASCADE, related_name="registrations")
    job_seeker = models.ForeignKey("accounts.JobSeekerProfile", on_delete=models.CASCADE, related_name="fair_registrations")
    registered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["registered_at"]
        constraints = [models.UniqueConstraint(fields=["fair", "job_seeker"], name="unique_fair_registration")]

    def __str__(self):
        return f"{self.job_seeker} -> {self.fair}"
