"""Forms for Module 2 - Job Recruitment."""
from django import forms
from django.utils import timezone

from apps.accounts.models import Industry
from apps.core.choices import FieldOfStudy
from apps.core.forms import DATE_SORT_CHOICES, StyledFormMixin, clean_skills_field

from .models import JobPosting, JobStatus, JobType


class JobPostingForm(StyledFormMixin, forms.ModelForm):
    """Create or edit a vacancy (REQ_F039 - REQ_F042)."""

    class Meta:
        model = JobPosting
        fields = ["title", "description", "requirements", "skills_required", "field_of_study", "job_type",
                  "location", "salary_min", "salary_max", "closing_date", "status"]
        labels = {"salary_min": "Minimum monthly salary (RM, optional)", "salary_max": "Maximum monthly salary (RM, optional)",
                  "skills_required": "Skills required"}
        help_texts = {
            "title": "For example: Junior Python Developer, or Marketing Intern (6 months).",
            "description": "What the person will do day to day, who they work with and what they will learn.",
            "requirements": "Qualifications and experience needed, one per line, e.g. Diploma or degree in IT.",
            "salary_min": "Leave both empty if you prefer not to state a salary; job seekers will see “Not stated”.",
            "location": "City or area, e.g. Kuala Lumpur, or Remote.",
        }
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
    salary = forms.ChoiceField(required=False, label="Salary range", choices=[
        ("", "Any salary"), ("below_2000", "Below RM 2,000"), ("2000_2999", "RM 2,000 - 2,999"),
        ("3000_4999", "RM 3,000 - 4,999"), ("5000_up", "RM 5,000 and above")])
    sort = forms.ChoiceField(required=False, label="Sort by", choices=[
        ("recent", "Most recent"), ("oldest", "Least recent"),
        ("salary_high", "Highest salary"), ("salary_low", "Lowest salary")])

    def is_searching(self):
        """True when a keyword, location or any filter or sort is in use."""
        data = self.data if self.is_bound else {}
        return bool(data.get("q") or data.get("location")) or self.has_more_options()

    def has_more_options(self):
        """True when a filter under More options is in use, so the page opens that panel."""
        data = self.data if self.is_bound else {}
        changed_sort = data.get("sort", "recent") not in ("", "recent")
        return changed_sort or any(data.get(name) for name in ("job_type", "field_of_study", "salary"))

    def active_filters(self):
        """One removable chip per filter in use: [{"label": "Location: Kuala Lumpur", "remove_url": "?q=..."}]."""
        if not self.is_valid():
            return []
        chips = []
        for name in ("q", "location", "job_type", "field_of_study", "salary"):
            value = self.cleaned_data.get(name)
            if not value:
                continue
            field = self.fields[name]
            shown = dict(field.choices).get(value, value) if hasattr(field, "choices") else value
            query = self.data.copy()
            query.pop(name, None)
            query.pop("page", None)
            chips.append({"label": f"{self[name].label}: {shown}", "remove_url": f"?{query.urlencode()}"})
        return chips


class CompanySearchForm(StyledFormMixin, forms.Form):
    """Search bar on the Companies page."""

    q = forms.CharField(required=False, max_length=100, label="Search",
                        widget=forms.TextInput(attrs={"placeholder": "Company name or location"}))
    industry = forms.ChoiceField(required=False, choices=[("", "All industries"), *Industry.choices])
    sort = forms.ChoiceField(required=False, label="Sort by",
                             choices=[("name", "Name (A-Z)"), ("vacancies", "Most vacancies")])


class PostingFilterForm(StyledFormMixin, forms.Form):
    """Filter form on My job postings (employer): keyword, status and sort."""

    q = forms.CharField(required=False, max_length=100, label="Search",
                        widget=forms.TextInput(attrs={"placeholder": "Job title or location"}))
    status = forms.ChoiceField(required=False, label="Status", choices=[
        ("", "All statuses"), (JobStatus.PUBLISHED, "Published"), (JobStatus.DRAFT, "Draft"), (JobStatus.CLOSED, "Closed")])
    sort = forms.ChoiceField(required=False, label="Sort by", choices=DATE_SORT_CHOICES)
