"""Forms for Module 2 - Job Recruitment."""
from django import forms
from django.utils import timezone

from apps.core.choices import FieldOfStudy
from apps.core.forms import StyledFormMixin, clean_skills_field

from .models import JobPosting, JobStatus, JobType


class JobPostingForm(StyledFormMixin, forms.ModelForm):
    """Create or edit a vacancy (REQ_F039 - REQ_F042)."""

    class Meta:
        model = JobPosting
        fields = ["title", "description", "requirements", "skills_required", "field_of_study", "job_type",
                  "location", "salary_min", "salary_max", "closing_date", "status"]
        labels = {"salary_min": "Minimum salary (RM, optional)", "salary_max": "Maximum salary (RM, optional)",
                  "skills_required": "Skills required"}
        widgets = {
            "closing_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "description": forms.Textarea(attrs={"rows": 5}),
            "requirements": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # A closed vacancy is closed with its own button; here the employer saves a draft or publishes.
        self.fields["status"].choices = [(JobStatus.DRAFT, "Save as draft"), (JobStatus.PUBLISHED, "Publish now")]
        if self.instance.pk and self.instance.status == JobStatus.CLOSED:
            self.fields["status"].choices = [(JobStatus.CLOSED, "Closed"), *self.fields["status"].choices]
        self.fields["status"].label = "Visibility"

    def clean_skills_required(self):
        return clean_skills_field(self.cleaned_data["skills_required"])

    def clean_closing_date(self):
        closing_date = self.cleaned_data["closing_date"]
        changed = self.instance.pk is None or closing_date != self.instance.closing_date
        if changed and closing_date < timezone.localdate():
            raise forms.ValidationError("The closing date cannot be in the past.")
        return closing_date


class JobSearchForm(StyledFormMixin, forms.Form):
    """Search bar on the job list. Every field is optional (REQ_F027, REQ_F028)."""

    q = forms.CharField(required=False, max_length=100, label="Keyword",
                        widget=forms.TextInput(attrs={"placeholder": "Title, skill or company"}))
    location = forms.CharField(required=False, max_length=100,
                               widget=forms.TextInput(attrs={"placeholder": "e.g. Kuala Lumpur"}))
    job_type = forms.ChoiceField(required=False, choices=[("", "Any type"), *JobType.choices], label="Job type")
    field_of_study = forms.ChoiceField(required=False, choices=[("", "Any field"), *FieldOfStudy.choices],
                                       label="Field of study")
    sort = forms.ChoiceField(required=False, label="Sort by", choices=[
        ("newest", "Newest first"), ("closing", "Closing soonest"), ("salary", "Highest salary")])
