"""Module 5 - AI Resume and Career Tools (plus the AI settings the Admin configures in Module 6)."""
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class AISettings(models.Model):
    """One row (id=1) holding the AI settings. Read fresh on every request, so changes apply without a restart."""

    resume_threshold = models.PositiveSmallIntegerField(
        default=70, validators=[MinValueValidator(0), MaxValueValidator(100)],
        verbose_name="Verified resume threshold (%)",
        help_text="Verified resume generation is offered when the analysis score is below this value.")
    analysis_enabled = models.BooleanField(default=True, verbose_name="Resume analysis")
    generation_enabled = models.BooleanField(default=True, verbose_name="Verified resume generation")
    recommendation_enabled = models.BooleanField(default=True, verbose_name="Job recommendation")
    fair_prep_enabled = models.BooleanField(default=True, verbose_name="Career fair preparation")
    skill_check_enabled = models.BooleanField(default=True, verbose_name="Skills check")
    updated_at = models.DateTimeField(auto_now=True)

    TRACKED_FIELDS = ["resume_threshold", "analysis_enabled", "generation_enabled", "recommendation_enabled",
                      "fair_prep_enabled", "skill_check_enabled"]

    class Meta:
        verbose_name = verbose_name_plural = "AI settings"

    def __str__(self):
        return "AI settings"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        settings_row, _ = cls.objects.get_or_create(pk=1)
        return settings_row


class AISettingChange(models.Model):
    """Audit trail of the AI settings (REQ_F144)."""

    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    setting = models.CharField(max_length=50)
    old_value = models.CharField(max_length=50)
    new_value = models.CharField(max_length=50)
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-changed_at", "-id"]

    def __str__(self):
        return f"{self.setting}: {self.old_value} -> {self.new_value}"


class AIFeature(models.TextChoices):
    ANALYSIS = "analysis", "Resume analysis"
    GENERATION = "generation", "Verified resume generation"
    RECOMMENDATION = "recommendation", "Job recommendation"
    FAIR_PREP = "fair_prep", "Career fair preparation"
    SKILL_CHECK = "skill_check", "Skills check"


class AIRequestLog(models.Model):
    """Outcome of each AI call; the latest ones give the AI service status on the dashboard (REQ_F126)."""

    feature = models.CharField(max_length=20, choices=AIFeature.choices)
    provider = models.CharField(max_length=20)
    succeeded = models.BooleanField()
    error = models.CharField(max_length=255, blank=True)
    duration_ms = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.feature} {'ok' if self.succeeded else 'failed'}"


class ResumeAnalysis(models.Model):
    """One saved result of F15 Analyse and Evaluate Resume (REQ_F095)."""

    job_seeker = models.ForeignKey("accounts.JobSeekerProfile", on_delete=models.CASCADE, related_name="analyses")
    resume = models.ForeignKey("accounts.Resume", null=True, on_delete=models.SET_NULL, related_name="analyses")
    job = models.ForeignKey("jobs.JobPosting", null=True, on_delete=models.SET_NULL, related_name="+")
    job_title = models.CharField(max_length=200, help_text="Kept in case the vacancy is deleted later.")
    resume_text = models.TextField(help_text="The text that was analysed.")
    overall_score = models.PositiveSmallIntegerField()
    breakdown = models.JSONField(help_text='{"structure": {"score": 80, "explanation": "..."}, ...}')
    matched_keywords = models.JSONField(default=list)
    missing_keywords = models.JSONField(default=list)
    recommendations = models.JSONField(default=list)
    provider = models.CharField(max_length=20)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name_plural = "Resume analyses"

    def __str__(self):
        return f"{self.job_seeker} - {self.job_title}: {self.overall_score}"

    @property
    def breakdown_items(self):
        """[(label, score, explanation), ...] in a fixed order for the template."""
        labels = {"structure": "Structure", "keywords": "Keywords", "clarity": "Clarity",
                  "completeness": "Completeness"}
        return [(label, self.breakdown.get(key, {}).get("score", 0), self.breakdown.get(key, {}).get("explanation", ""))
                for key, label in labels.items()]


class FlagStatus(models.TextChoices):
    PENDING = "pending", "Needs your decision"
    CONFIRMED = "confirmed", "Confirmed as true"
    REMOVED = "removed", "Removed"


class VerifiedResume(models.Model):
    """F16: an improved resume saved as a new version linked to the original (REQ_F105)."""

    job_seeker = models.ForeignKey("accounts.JobSeekerProfile", on_delete=models.CASCADE,
                                   related_name="verified_resumes")
    original_resume = models.ForeignKey("accounts.Resume", null=True, on_delete=models.SET_NULL,
                                        related_name="improved_versions")
    analysis = models.ForeignKey(ResumeAnalysis, on_delete=models.CASCADE, related_name="verified_resumes")
    version = models.PositiveSmallIntegerField(default=1)
    original_text = models.TextField()
    content = models.TextField(help_text="The improved resume; the job seeker can edit it (REQ_F102).")
    # [{"id": 1, "text": "Kubernetes", "kind": "skill", "status": "pending"}, ...]
    flagged_items = models.JSONField(default=list)
    new_score = models.PositiveSmallIntegerField(null=True, blank=True)
    provider = models.CharField(max_length=20)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"Verified resume v{self.version} for {self.job_seeker}"

    @property
    def pending_flags(self):
        return [item for item in self.flagged_items if item["status"] == FlagStatus.PENDING]

    @property
    def can_download(self):
        """REQ_F101: every flagged item must be removed or confirmed first."""
        return not self.pending_flags


class JobRecommendation(models.Model):
    """F17: the latest recommended jobs of a job seeker, kept until their profile or the vacancies change."""

    job_seeker = models.OneToOneField("accounts.JobSeekerProfile", on_delete=models.CASCADE,
                                      related_name="job_recommendation")
    results = models.JSONField(default=list)      # [{"job_id": 1, "score": 90, "reason": "..."}, ...]
    provider = models.CharField(max_length=20, blank=True)
    profile_key = models.CharField(max_length=64, blank=True)  # changes when the skills, field of study or resume change
    compared_jobs = models.JSONField(default=list)             # ids of the vacancies that were compared
    updated_at = models.DateTimeField(null=True, blank=True)
    tried_at = models.DateTimeField(null=True, blank=True)     # an update that has not succeeded (yet)
    is_running = models.BooleanField(default=False)            # an update that started at tried_at is still busy

    def __str__(self):
        return f"Recommended jobs for {self.job_seeker}"


class FairGoal(models.TextChoices):
    JOB = "job", "Find a job or internship"
    EXPLORE = "explore", "Explore careers"
    LEARN = "learn", "Learn skills"
    NETWORK = "network", "Network"


class FairItemLabel(models.Model):
    """F18: what one agenda session or booth is about, read by the AI once and used for every student's plan."""

    content_key = models.CharField(max_length=64, unique=True)  # made from the text of the item (services/fair_labels.py)
    kind = models.CharField(max_length=10)                      # "session" or "booth"
    title = models.CharField(max_length=200, blank=True)        # only to recognise it in the admin site
    goals = models.JSONField(default=dict)                      # {"job": 0, "explore": 1, "learn": 2, "network": 0}
    skills = models.JSONField(default=list)                     # skills a session teaches
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.kind}: {self.title}"


class FairPlan(models.Model):
    """F18: a saved career fair plan for one registration (REQ_F120)."""

    registration = models.OneToOneField("career_fairs.FairRegistration", on_delete=models.CASCADE,
                                        related_name="plan")
    goals = models.JSONField(default=list)
    # {"employers": [...], "extra": [...], "others": [...], "sessions": [...], "schedule": [...], ...}: see decide_plan
    plan = models.JSONField(default=dict)
    provider = models.CharField(max_length=20, blank=True)  # who wrote the advice; empty if the AI was busy
    facts_key = models.CharField(max_length=64, blank=True)  # changes when the goals, profile or fair change
    is_basic = models.BooleanField(default=False)            # made while the AI was busy
    generated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Plan for {self.registration}"

    @property
    def goal_labels(self):
        return [FairGoal(goal).label for goal in self.goals if goal in FairGoal.values]
