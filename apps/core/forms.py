"""Shared form behaviour: every form in CareerBridge gets Bootstrap styling automatically."""
from django import forms


class StyledFormMixin:
    """Adds Bootstrap classes to every field, and marks fields with errors in red.

    Use it first in the class list:  class ProfileForm(StyledFormMixin, forms.ModelForm)
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, (forms.CheckboxInput, forms.CheckboxSelectMultiple, forms.RadioSelect)):
                css = "form-check-input"  # for radio/checkbox lists the class goes on every option
            elif isinstance(widget, (forms.Select, forms.SelectMultiple)):
                css = "form-select"
            else:
                css = "form-control"
            if css:
                widget.attrs["class"] = f"{widget.attrs.get('class', '')} {css}".strip()

    def full_clean(self):
        super().full_clean()
        for name in self.errors:
            if name in self.fields:
                widget = self.fields[name].widget
                widget.attrs["class"] = f"{widget.attrs.get('class', '')} is-invalid".strip()
                widget.attrs["aria-invalid"] = "true"


# Sort choices shared by every list that is sorted by date added (Users, Job postings, Applications)
DATE_SORT_CHOICES = [("recent", "Most recent"), ("oldest", "Least recent")]


def clean_skills_field(text, required=True):
    """Validate a comma-separated skills field and return it tidied: 'Python, Django, SQL'."""
    from .skills import MAX_SKILL_LENGTH, MAX_SKILLS, clean_skills_text

    skills = clean_skills_text(text)
    if required and not skills:
        raise forms.ValidationError("Enter at least one skill.")
    if len(skills) > MAX_SKILLS:
        raise forms.ValidationError(f"Enter at most {MAX_SKILLS} skills.")
    if any(len(s) > MAX_SKILL_LENGTH for s in skills):
        raise forms.ValidationError(
            f"Each skill must be at most {MAX_SKILL_LENGTH} characters. Did you forget a comma between skills?"
        )
    return ", ".join(skills)
