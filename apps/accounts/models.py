"""Module 1 - Account and Access: users, job seeker profiles, resumes and company profiles."""
import uuid

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.validators import URLValidator
from django.db import models
from django.utils import timezone

from apps.core.choices import FieldOfStudy
from apps.core.skills import parse_skills
from apps.core.validators import validate_logo_image, validate_resume_pdf

# Only normal web links: blocks things like "javascript:alert(1)".
http_url = URLValidator(schemes=["http", "https"])


class Role(models.TextChoices):
    """The three kinds of user. First value is stored in the database, second is shown to people."""

    JOB_SEEKER = "job_seeker", "Job Seeker"
    EMPLOYER = "employer", "Employer"
    ADMIN = "admin", "Admin"


class UserManager(BaseUserManager):
    use_in_migrations = True

    @classmethod
    def normalize_email(cls, email):
        # "Ali@Gmail.com" and "ali@gmail.com" must be the same account (REQ_F003)
        return (email or "").strip().lower()

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("Users must have an email address.")
        extra_fields.setdefault("role", Role.JOB_SEEKER)
        user = self.model(email=self.normalize_email(email), **extra_fields)
        user.set_password(password)  # stores a hash, never the real password (REQ_F004)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        # The superuser is always a CareerBridge Admin and can also open /django-admin/.
        extra_fields.update(role=Role.ADMIN, is_staff=True, is_superuser=True)
        extra_fields.setdefault("full_name", "Administrator")
        return self.create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """Logs in with email and has exactly one role."""

    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=100)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.JOB_SEEKER)
    is_active = models.BooleanField(default=True, help_text="Untick to deactivate the account.")
    is_staff = models.BooleanField(default=False, help_text="Can open the Django admin site.")
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    class Meta:
        ordering = ["-date_joined"]

    def __str__(self):
        return self.email

    def clean(self):
        super().clean()
        self.email = UserManager.normalize_email(self.email)

    def get_full_name(self):
        return self.full_name

    def get_short_name(self):
        return self.full_name.split(" ")[0] if self.full_name else self.email

    # Shortcuts for views and templates, e.g. {% if user.is_employer %}
    @property
    def is_job_seeker(self):
        return self.role == Role.JOB_SEEKER

    @property
    def is_employer(self):
        return self.role == Role.EMPLOYER

    @property
    def is_portal_admin(self):
        return self.role == Role.ADMIN


class EducationLevel(models.TextChoices):
    SPM = "spm", "SPM / O-Level"
    DIPLOMA = "diploma", "Diploma"
    DEGREE = "degree", "Bachelor's Degree"
    MASTER = "master", "Master's Degree"
    PHD = "phd", "PhD"


class JobSeekerProfile(models.Model):
    """Personal details, education, skills and experience of a job seeker (REQ_F012)."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="jobseeker_profile")
    phone = models.CharField(max_length=20, blank=True)
    location = models.CharField(max_length=100, blank=True)
    education_level = models.CharField(max_length=20, choices=EducationLevel.choices, blank=True)
    institution = models.CharField(max_length=150, blank=True)
    field_of_study = models.CharField(max_length=20, choices=FieldOfStudy.choices, blank=True)
    skills = models.CharField(max_length=500, blank=True, help_text="Separate skills with commas, e.g. Python, Django, SQL")
    experience_summary = models.TextField(blank=True)
    linkedin_url = models.URLField(blank=True, validators=[http_url])
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.user.full_name

    @property
    def full_name(self):
        return self.user.full_name

    def get_skills_set(self):
        return parse_skills(self.skills)

    @property
    def profile_resume(self):
        """The resume currently set as the profile resume, or None."""
        return self.resumes.filter(is_profile_resume=True).first()

    @property
    def is_complete(self):
        return bool(self.education_level and self.field_of_study and self.get_skills_set())


def resume_upload_path(instance, filename):
    # A random name, so nobody can guess another person's resume address.
    return f"resumes/{instance.owner_id}/{uuid.uuid4().hex}.pdf"


class Resume(models.Model):
    """An uploaded PDF resume. Old resumes are kept, because applications point to the one they sent."""

    owner = models.ForeignKey(JobSeekerProfile, on_delete=models.CASCADE, related_name="resumes")
    file = models.FileField(upload_to=resume_upload_path, validators=[validate_resume_pdf])
    original_name = models.CharField(max_length=255)
    extracted_text = models.TextField(blank=True, help_text="Empty when the PDF has no text (e.g. a scan).")
    is_profile_resume = models.BooleanField(default=False)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at"]
        constraints = [
            # Only one profile resume per job seeker
            models.UniqueConstraint(
                fields=["owner"], condition=models.Q(is_profile_resume=True), name="one_profile_resume_per_owner"
            ),
        ]

    def __str__(self):
        return self.original_name

    @property
    def has_text(self):
        return bool(self.extracted_text.strip())


class Industry(models.TextChoices):
    TECHNOLOGY = "technology", "Technology"
    FINANCE = "finance", "Finance"
    HEALTHCARE = "healthcare", "Healthcare"
    EDUCATION = "education", "Education"
    MANUFACTURING = "manufacturing", "Manufacturing"
    RETAIL = "retail", "Retail"
    OTHER = "other", "Other"


def logo_upload_path(instance, filename):
    extension = filename.rsplit(".", 1)[-1].lower()
    return f"logos/{uuid.uuid4().hex}.{extension}"


class Company(models.Model):
    """The employer's company profile (REQ_F018 - REQ_F022)."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="company")
    company_name = models.CharField(max_length=200)
    industry = models.CharField(max_length=20, choices=Industry.choices, default=Industry.OTHER)
    description = models.TextField(blank=True)
    contact_email = models.EmailField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    website = models.URLField(blank=True, validators=[http_url])
    location = models.CharField(max_length=150, blank=True)
    logo = models.ImageField(upload_to=logo_upload_path, blank=True, validators=[validate_logo_image])
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "Companies"
        ordering = ["company_name"]

    def __str__(self):
        return self.company_name

    @property
    def is_complete(self):
        """Has the details job seekers need before the company can post jobs."""
        return bool(self.company_name and self.description and self.contact_email and self.location)
