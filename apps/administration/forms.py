"""Forms for Module 6 - Administration."""
from django import forms

from apps.accounts.models import Role
from apps.ai_tools.models import AISettings
from apps.applications.models import ApplicationStatus
from apps.core.forms import DATE_SORT_CHOICES, FilterForm, StyledFormMixin
from apps.core.models import ConcernReport
from apps.jobs.models import JobStatus


class UserFilterForm(FilterForm):
    """REQ_F191."""

    q = forms.CharField(required=False, max_length=100, label="Search",
                        widget=forms.TextInput(attrs={"placeholder": "Name or email"}))
    role = forms.ChoiceField(required=False, label="Role", choices=[("", "All roles"), *Role.choices])
    status = forms.ChoiceField(required=False, label="Status", choices=[("", "All statuses"), ("active", "Active"),
                                                        ("deactivated", "Deactivated")])
    sort = forms.ChoiceField(required=False, label="Sort by", choices=[*DATE_SORT_CHOICES, ("name", "Name (A-Z)")])


class PostingFilterForm(FilterForm):
    q = forms.CharField(required=False, max_length=100, label="Search",
                        widget=forms.TextInput(attrs={"placeholder": "Title or company"}))
    status = forms.ChoiceField(required=False, label="Status", choices=[("", "All statuses"), *JobStatus.choices, ("hidden", "Hidden")])
    sort = forms.ChoiceField(required=False, label="Sort by", choices=DATE_SORT_CHOICES)


class ApplicationFilterForm(FilterForm):
    q = forms.CharField(required=False, max_length=100, label="Search",
                        widget=forms.TextInput(attrs={"placeholder": "Applicant, vacancy or company"}))
    status = forms.ChoiceField(required=False, label="Status", choices=[("", "All statuses"), *ApplicationStatus.choices])
    sort = forms.ChoiceField(required=False, label="Sort by", choices=DATE_SORT_CHOICES)


class HidePostingForm(StyledFormMixin, forms.Form):
    """REQ_F198: a reason is required."""

    reason = forms.CharField(min_length=5, max_length=500, label="Reason for hiding",
                             widget=forms.Textarea(attrs={"rows": 3}),
                             help_text="The employer will see this reason on their Job Postings page.")


class AISettingsForm(StyledFormMixin, forms.ModelForm):
    """REQ_F202 - REQ_F204."""

    resume_threshold = forms.IntegerField(min_value=0, max_value=100, label="Verified resume threshold (%)",
                                          help_text="A whole number from 0 to 100.")

    class Meta:
        model = AISettings
        fields = AISettings.TRACKED_FIELDS


class ConcernFilterForm(FilterForm):
    """Search and filter bar of the Concerns page (REQ_F211)."""

    STATUS_CHOICES = [("", "All statuses"), *ConcernReport.Status.choices]

    q = forms.CharField(required=False, max_length=100, label="Search",
                        widget=forms.TextInput(attrs={"placeholder": "Name, email or message"}))
    status = forms.ChoiceField(required=False, label="Status", choices=STATUS_CHOICES)
    sort = forms.ChoiceField(required=False, label="Sort by", choices=DATE_SORT_CHOICES)
