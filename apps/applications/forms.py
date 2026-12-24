"""Forms for applying (Module 2) and reviewing applicants (Module 3)."""
from django import forms
from django.utils import timezone

from apps.core.forms import FilterForm, StyledFormMixin
from apps.core.validators import validate_resume_pdf

from .models import ApplicationStatus


class ApplyForm(StyledFormMixin, forms.Form):
    """Choose a resume and write an optional cover note (REQ_F033, REQ_F034)."""

    PROFILE, UPLOAD = "profile", "upload"

    resume_choice = forms.ChoiceField(label="Resume", widget=forms.RadioSelect)
    new_resume = forms.FileField(required=False, label="Upload a PDF (max 5 MB)", validators=[validate_resume_pdf],
                                 widget=forms.FileInput(attrs={"accept": "application/pdf"}))
    cover_note = forms.CharField(required=False, label="Cover note (optional)", max_length=5000,
                                 widget=forms.Textarea(attrs={"rows": 6}))

    def __init__(self, *args, profile_resume=None, **kwargs):
        super().__init__(*args, **kwargs)
        choices = []
        if profile_resume:
            choices.append((self.PROFILE, f"Use my profile resume ({profile_resume.original_name})"))
        choices.append((self.UPLOAD, "Upload a different PDF for this application"))
        self.fields["resume_choice"].choices = choices
        self.fields["resume_choice"].initial = choices[0][0]

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("resume_choice") == self.UPLOAD and not cleaned.get("new_resume"):
            self.add_error("new_resume", "Choose a PDF file to upload.")
        return cleaned


class StatusUpdateForm(StyledFormMixin, forms.Form):
    """New status, with an optional message and, for shortlisted applicants only, interview details."""

    INTERVIEW_FIELDS = ("interview_date", "interview_time", "interview_location")
    DETAIL_FIELDS = (*INTERVIEW_FIELDS, "message")

    status = forms.ChoiceField(choices=ApplicationStatus.choices, label="New status")
    interview_date = forms.DateField(required=False, label="Date", widget=forms.DateInput(attrs={"type": "date"}))
    interview_time = forms.TimeField(required=False, label="Time", widget=forms.TimeInput(attrs={"type": "time"}))
    interview_location = forms.CharField(required=False, max_length=255, label="Location", widget=forms.TextInput(
        attrs={"placeholder": "e.g. Level 12, Menara GreenLeaf, Jalan Ampang, Kuala Lumpur"}))
    message = forms.CharField(required=False, max_length=500, label="Message to the applicant (optional)",
                              widget=forms.Textarea(attrs={"rows": 3, "placeholder": "e.g. Please bring your IC."}))

    def clean_interview_date(self):
        date = self.cleaned_data["interview_date"]
        if date and date < timezone.localdate():
            raise forms.ValidationError("The interview date cannot be in the past.")
        return date

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("interview_time") and not cleaned.get("interview_date"):
            self.add_error("interview_date", "Choose the interview date too.")
        for name in ("interview_location", "message"):
            cleaned[name] = (cleaned.get(name) or "").strip()
        if (cleaned.get("status") not in (None, ApplicationStatus.SHORTLISTED)
                and any(cleaned.get(name) for name in self.INTERVIEW_FIELDS)):
            self.add_error("status", "Choose Shortlisted to send interview details, or leave them empty.")
        return cleaned

    def details(self):
        """The interview details and message that were filled in (empty ones left out)."""
        return {name: self.cleaned_data[name] for name in self.DETAIL_FIELDS if self.cleaned_data.get(name)}


class ReceivedFilterForm(FilterForm):
    """Applications received (employer): applicant, vacancy, status and sort."""

    SORT_CHOICES = [("recent", "Most recent"), ("oldest", "Least recent"), ("name", "Applicant name")]

    q = forms.CharField(required=False, max_length=100, label="Search",
                        widget=forms.TextInput(attrs={"placeholder": "Applicant name or email"}))
    job = forms.ModelChoiceField(queryset=None, required=False, label="Vacancy", empty_label="All vacancies")
    status = forms.ChoiceField(required=False, label="Status",
                               choices=[("", "All statuses")] + list(ApplicationStatus.choices))
    sort = forms.ChoiceField(required=False, choices=SORT_CHOICES, label="Sort by")

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        if company is None:          # Applicants for one vacancy: no vacancy filter
            del self.fields["job"]
        else:
            self.fields["job"].queryset = company.job_postings.order_by("title")


class MyApplicationFilterForm(FilterForm):
    """My applications (job seeker): job or company, status and sort (?status= from the dashboard still works)."""

    q = forms.CharField(required=False, max_length=100, label="Search",
                        widget=forms.TextInput(attrs={"placeholder": "Job title or company"}))
    status = forms.ChoiceField(required=False, label="Status",
                               choices=[("", "All statuses")] + list(ApplicationStatus.choices))
    sort = forms.ChoiceField(required=False, label="Sort by", choices=[("recent", "Most recent"), ("oldest", "Least recent")])
