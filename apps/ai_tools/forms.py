"""Forms for Module 5 - AI Resume and Career Tools."""
from django import forms

from apps.core.forms import StyledFormMixin
from apps.core.validators import validate_resume_pdf
from apps.jobs.models import JobPosting

from .models import FairGoal


class JobChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, job):
        return f"{job.title} - {job.employer.company_name}"


class AnalysisForm(StyledFormMixin, forms.Form):
    """REQ_F086, REQ_F087: profile resume or a new PDF, and a target vacancy."""

    PROFILE, UPLOAD = "profile", "upload"

    resume_choice = forms.ChoiceField(label="Resume", widget=forms.RadioSelect)
    new_resume = forms.FileField(required=False, label="Upload a PDF (max 5 MB)", validators=[validate_resume_pdf],
                                 widget=forms.FileInput(attrs={"accept": "application/pdf"}))
    job = JobChoiceField(queryset=JobPosting.objects.none(), label="Target vacancy",
                         empty_label="Choose a published vacancy")

    def __init__(self, *args, profile_resume=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["job"].queryset = JobPosting.objects.visible().select_related("employer").order_by("title")
        choices = []
        if profile_resume:
            choices.append((self.PROFILE, f"My profile resume ({profile_resume.original_name})"))
        choices.append((self.UPLOAD, "Upload a different PDF"))
        self.fields["resume_choice"].choices = choices
        self.fields["resume_choice"].initial = choices[0][0]

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("resume_choice") == self.UPLOAD and not cleaned.get("new_resume"):
            self.add_error("new_resume", "Choose a PDF file to upload.")
        return cleaned


class VerifiedResumeEditForm(StyledFormMixin, forms.Form):
    content = forms.CharField(label="Improved resume", max_length=20000,
                              widget=forms.Textarea(attrs={"rows": 22, "class": "font-monospace small"}),
                              help_text="Headings in CAPITALS on their own line; bullet points start with '- '.")


class FairGoalsForm(StyledFormMixin, forms.Form):
    """REQ_F114: one or more goals."""

    goals = forms.MultipleChoiceField(choices=FairGoal.choices, widget=forms.CheckboxSelectMultiple,
                                      label="What do you want from this fair?",
                                      error_messages={"required": "Choose at least one goal."})
