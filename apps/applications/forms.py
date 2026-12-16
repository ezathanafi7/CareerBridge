"""Forms for applying (Module 2) and reviewing applicants (Module 3)."""
from django import forms

from apps.core.forms import StyledFormMixin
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


class ApplicantFilterForm(StyledFormMixin, forms.Form):
    status = forms.ChoiceField(required=False, choices=[("", "All statuses"), *ApplicationStatus.choices],
                               label="Status")


class StatusUpdateForm(StyledFormMixin, forms.Form):
    status = forms.ChoiceField(choices=ApplicationStatus.choices, label="New status")
