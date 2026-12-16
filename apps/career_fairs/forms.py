"""Forms for Module 4 - Career Fair Management."""
from django import forms
from django.utils import timezone

from apps.core.forms import StyledFormMixin, clean_skills_field
from apps.jobs.models import JobPosting

from .models import AgendaSession, CareerFair, FairParticipation, ParticipationStatus

TIME_INPUT = forms.TimeInput(attrs={"type": "time"}, format="%H:%M")
DATE_INPUT = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class CareerFairForm(StyledFormMixin, forms.ModelForm):
    """Create or edit a fair (REQ_F073, REQ_F074)."""

    class Meta:
        model = CareerFair
        fields = ["name", "description", "date", "start_time", "end_time", "venue", "virtual_link",
                  "registration_deadline", "capacity"]
        labels = {"venue": "Venue (on-site)", "virtual_link": "Virtual link", "capacity": "Capacity (optional)"}
        widgets = {"date": DATE_INPUT, "registration_deadline": DATE_INPUT, "start_time": TIME_INPUT,
                   "end_time": TIME_INPUT, "description": forms.Textarea(attrs={"rows": 4})}

    def clean_date(self):
        date = self.cleaned_data["date"]
        changed = self.instance.pk is None or date != self.instance.date
        if changed and date <= timezone.localdate():
            raise forms.ValidationError("The fair date must be in the future.")
        return date

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("venue") and not cleaned.get("virtual_link"):
            self.add_error("venue", "Enter a venue, a virtual link, or both.")
        return cleaned


class AgendaSessionForm(StyledFormMixin, forms.ModelForm):
    """Agenda session; refuses times outside the fair's start and end (REQ_F077)."""

    class Meta:
        model = AgendaSession
        fields = ["title", "session_type", "speaker", "start_time", "end_time", "location", "topics"]
        labels = {"session_type": "Type", "topics": "Topics or skills covered"}
        widgets = {"start_time": TIME_INPUT, "end_time": TIME_INPUT}

    def __init__(self, *args, fair, **kwargs):
        super().__init__(*args, **kwargs)
        self.fair = fair

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("start_time"), cleaned.get("end_time")
        if start and end:
            if end <= start:
                self.add_error("end_time", "The session must end after it starts.")
            elif start < self.fair.start_time or end > self.fair.end_time:
                raise forms.ValidationError(
                    f"The session must be within the fair's time "
                    f"({self.fair.start_time:%H:%M} to {self.fair.end_time:%H:%M}).")
        return cleaned


class ParticipationForm(StyledFormMixin, forms.ModelForm):
    """The employer's fair details (REQ_F069)."""

    class Meta:
        model = FairParticipation
        fields = ["booth_purpose", "roles_offered", "required_skills", "field_of_study", "linked_vacancies"]
        widgets = {"linked_vacancies": forms.CheckboxSelectMultiple}
        labels = {"linked_vacancies": "Link your open vacancies (optional)"}

    def __init__(self, *args, company, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["linked_vacancies"].queryset = JobPosting.objects.visible().filter(employer=company)
        self.fields["required_skills"].required = True
        self.fields["field_of_study"].required = True

    def clean_required_skills(self):
        return clean_skills_field(self.cleaned_data["required_skills"])


class ParticipationDecisionForm(StyledFormMixin, forms.Form):
    """Admin decision on a join request, with a booth number when approving (REQ_F081, REQ_F082)."""

    decision = forms.ChoiceField(choices=[(ParticipationStatus.APPROVED, "Approve"),
                                          (ParticipationStatus.REJECTED, "Reject")])
    booth_number = forms.CharField(max_length=20, required=False, label="Booth number")

    def __init__(self, *args, participation, **kwargs):
        super().__init__(*args, **kwargs)
        self.participation = participation

    def clean(self):
        cleaned = super().clean()
        booth = (cleaned.get("booth_number") or "").strip().upper()
        cleaned["booth_number"] = booth
        if cleaned.get("decision") == ParticipationStatus.APPROVED:
            if not booth:
                self.add_error("booth_number", "Enter a booth number to approve this employer.")
            elif (FairParticipation.objects.filter(fair=self.participation.fair, booth_number=booth)
                  .exclude(id=self.participation.id).exists()):
                self.add_error("booth_number", "This booth number is already assigned in this fair. "
                                               "Enter another booth number.")
        return cleaned
