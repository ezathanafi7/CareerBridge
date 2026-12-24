"""Forms for Module 1 - Account and Access."""
import logging
from urllib.parse import urlparse

from django import forms
from django.conf import settings
from django.contrib.auth import password_validation
from django.contrib.auth.forms import BaseUserCreationForm, PasswordChangeForm, PasswordResetForm, SetPasswordForm
from django.core.cache import cache

from apps.core.forms import StyledFormMixin, clean_skills_field
from apps.core.validators import validate_resume_pdf

from .models import Company, JobSeekerProfile, Role, User, UserManager


class RegisterForm(StyledFormMixin, BaseUserCreationForm):
    """One sign-up form for job seekers and employers (REQ_F001). Admins can't sign up (REQ_F005)."""

    role = forms.ChoiceField(
        choices=[(Role.JOB_SEEKER, "Job Seeker"), (Role.EMPLOYER, "Employer")],
        label="I am a",
        widget=forms.RadioSelect,
    )
    company_name = forms.CharField(
        max_length=200, required=False, help_text="Employers only: the name job seekers will see."
    )

    field_order = ["role", "full_name", "company_name", "email", "password1", "password2"]

    class Meta:
        model = User
        fields = ("email", "full_name", "role")
        labels = {"full_name": "Full name"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Shorter wording on the page only: the password validators themselves are unchanged.
        self.fields["password1"].help_text = ("At least 8 characters. Avoid common passwords, numbers only, "
                                              "or anything close to your name or email.")
        self.fields["password2"].label = "Confirm password"
        self.fields["password2"].help_text = ""
        self.fields["password2"].widget.attrs.pop("aria-describedby", None)
        self._describe_fields()

    def clean_email(self):
        return UserManager.normalize_email(self.cleaned_data["email"])

    def clean_full_name(self):
        name = self.cleaned_data["full_name"].strip()
        if not name:
            raise forms.ValidationError("This field is required.")
        return name

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("role") == Role.EMPLOYER and not (cleaned.get("company_name") or "").strip():
            self.add_error("company_name", "Enter your company name.")
        return cleaned


class LoginForm(StyledFormMixin, forms.Form):
    email = forms.EmailField(widget=forms.EmailInput(attrs={"autocomplete": "email", "autofocus": True}))
    password = forms.CharField(widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))


logger = logging.getLogger("careerbridge.email")

# At most 3 reset emails per address per hour, however many times the form is sent (the page looks the same).
RESET_EMAILS_PER_HOUR = 3


class PasswordResetRequestForm(StyledFormMixin, PasswordResetForm):
    """Forgot password: sends a one-time link (F02 extension).

    Django's form already skips deactivated accounts and accounts without a password (Google only),
    and the page shows the same message whatever happens, so nobody can find out which emails have accounts.
    """

    email = forms.EmailField(label="Email", max_length=254,
                             widget=forms.EmailInput(attrs={"autocomplete": "email", "autofocus": True}))

    def clean_email(self):
        return UserManager.normalize_email(self.cleaned_data["email"])

    def save(self, **kwargs):
        email = self.cleaned_data["email"]
        key = f"password-reset:{email}"
        cache.add(key, 0, timeout=60 * 60)
        if cache.incr(key) > RESET_EMAILS_PER_HOUR:
            logger.info("Password reset email not sent: hourly limit reached for one address.")
            return
        if settings.SITE_URL:  # links in emails use the real public address, never the request's Host header
            parts = urlparse(settings.SITE_URL)
            kwargs.update(domain_override=parts.netloc, use_https=parts.scheme == "https")
        super().save(**kwargs)

    def send_mail(self, subject_template_name, email_template_name, context, from_email, to_email,
                  html_email_template_name=None):
        context["expiry_minutes"] = settings.PASSWORD_RESET_TIMEOUT // 60
        try:
            super().send_mail(subject_template_name, email_template_name, context, from_email, to_email,
                              html_email_template_name)
        except Exception:  # noqa: BLE001 - the email service failed; the person still sees the neutral page
            # Never log the link itself.
            logger.exception("Password reset email could not be sent.")


class NewPasswordForm(StyledFormMixin, SetPasswordForm):
    """Choose a new password (reset link) or add a first password (Google account)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("new_password1", "new_password2"):
            self.fields[name].widget.attrs["autocomplete"] = "new-password"
        self.fields["new_password1"].help_text = password_validation.password_validators_help_text_html()


class ChangePasswordForm(StyledFormMixin, PasswordChangeForm):
    """Change password while signed in: needs the current password."""


class ConfirmPasswordForm(StyledFormMixin, forms.Form):
    """'Confirm it's you' before a sensitive change, for accounts that have a password."""

    password = forms.CharField(label="Current password",
                               widget=forms.PasswordInput(attrs={"autocomplete": "current-password", "autofocus": True}))

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_password(self):
        password = self.cleaned_data["password"]
        if not self.user.check_password(password):
            raise forms.ValidationError("That password is not correct.")
        return password


class JobSeekerProfileForm(StyledFormMixin, forms.ModelForm):
    """Profile details plus an optional new resume (REQ_F012 - REQ_F016)."""

    full_name = forms.CharField(max_length=100)
    resume = forms.FileField(
        required=False,
        label="Resume (PDF, max 5 MB)",
        help_text="Uploading a new file replaces your profile resume. Applications you already sent keep their resume.",
        validators=[validate_resume_pdf],
        widget=forms.FileInput(attrs={"accept": "application/pdf"}),
    )

    class Meta:
        model = JobSeekerProfile
        fields = ["full_name", "phone", "location", "education_level", "institution", "field_of_study",
                  "skills", "experience_summary", "linkedin_url"]
        labels = {"linkedin_url": "LinkedIn profile (optional)", "experience_summary": "Experience summary (optional)",
                  "location": "City / area (optional)"}
        help_texts = {"location": "For example, Shah Alam, Selangor. A full home address isn't needed."}
        widgets = {"experience_summary": forms.Textarea(attrs={"rows": 5}),
                   "skills": forms.Textarea(attrs={"rows": 2})}  # grows with the text (see .skills-check in style.css)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["full_name"].initial = self.instance.user.full_name
        for name in ("education_level", "field_of_study", "skills"):
            self.fields[name].required = True

    def clean_full_name(self):
        name = self.cleaned_data["full_name"].strip()
        if not name:
            raise forms.ValidationError("This field is required.")
        return name

    def clean_skills(self):
        return clean_skills_field(self.cleaned_data["skills"])

    def clean_linkedin_url(self):
        url = self.cleaned_data["linkedin_url"]
        if url:
            host = urlparse(url).netloc.lower()
            if not (host == "linkedin.com" or host.endswith(".linkedin.com")):
                raise forms.ValidationError("Enter a LinkedIn profile link (linkedin.com).")
        return url


class CompanyForm(StyledFormMixin, forms.ModelForm):
    """Company profile with an optional JPG/PNG logo (REQ_F018 - REQ_F021)."""

    class Meta:
        model = Company
        fields = ["company_name", "industry", "description", "contact_email", "phone", "website", "location", "logo"]
        labels = {"logo": "Company logo (optional, JPG or PNG, max 2 MB)", "location": "Address"}
        widgets = {
            "description": forms.Textarea(attrs={"rows": 5}),
            "logo": forms.ClearableFileInput(attrs={"accept": "image/png,image/jpeg"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("description", "contact_email", "location"):
            self.fields[name].required = True
