"""Forms for Module 1 - Account and Access."""
from urllib.parse import urlparse

from django import forms
from django.contrib.auth.forms import BaseUserCreationForm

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
        labels = {"linkedin_url": "LinkedIn profile (optional)", "experience_summary": "Experience summary"}
        widgets = {"experience_summary": forms.Textarea(attrs={"rows": 5})}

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
        labels = {"logo": "Company logo (optional, JPG or PNG, max 2 MB)", "location": "Location / address"}
        widgets = {
            "description": forms.Textarea(attrs={"rows": 5}),
            "logo": forms.ClearableFileInput(attrs={"accept": "image/png,image/jpeg"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("description", "contact_email", "location"):
            self.fields[name].required = True
