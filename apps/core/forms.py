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
        self._describe_fields()

    def _describe_fields(self):
        """Point each box at its help text and error message (ids written by templates/includes/field.html)."""
        errors = getattr(self, "_errors", None) or {}
        for name, field in self.fields.items():
            # The same id as BoundField.auto_id, worked out without creating the BoundField: a BoundField made now
            # would keep the label as it is now, before a form's own __init__ changes it.
            auto_id = self.auto_id % self.add_prefix(name) if self.auto_id and "%s" in str(self.auto_id) else ""
            if not auto_id:
                continue
            ids = []
            if field.help_text:
                ids.append(f"{auto_id}_help")
            if name in errors:
                ids.append(f"{auto_id}_error")
            if ids and not isinstance(field.widget, (forms.RadioSelect, forms.CheckboxSelectMultiple)):
                field.widget.attrs["aria-describedby"] = " ".join(ids)

    def full_clean(self):
        super().full_clean()
        for name in self.errors:
            if name in self.fields:
                widget = self.fields[name].widget
                widget.attrs["class"] = f"{widget.attrs.get('class', '')} is-invalid".strip()
                widget.attrs["aria-invalid"] = "true"
        self._describe_fields()


class FilterForm(StyledFormMixin, forms.Form):
    """Search and filter bar of a list page, shown by templates/includes/filter_form.html.

    Large screens show everything in one row. Phones and tablets show the text boxes only (search, and location if there
    is one); the dropdowns are under "More options".
    """

    always_more_options = False  # True: too many filters for one row, so large screens have the button as well

    def text_fields(self):
        return [field for field in self if not hasattr(field.field, "choices")]

    def option_fields(self):
        return [field for field in self if hasattr(field.field, "choices")]

    def options_in_use(self):
        """How many dropdowns are not on their first choice ("All ..." or the usual order)."""
        in_use = 0
        for field in self.option_fields():
            first = next(iter(field.field.choices), ("", ""))[0]
            value = str(self.data.get(field.html_name, "")) if self.is_bound else ""
            in_use += value not in ("", str(first))
        return in_use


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


class SupportForm(StyledFormMixin, forms.Form):
    """Contact and Support / Report a concern. No attachments: never send passwords or documents here."""

    name = forms.CharField(max_length=100, widget=forms.TextInput(attrs={"autocomplete": "name"}))
    email = forms.EmailField(label="Email for our reply", widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    topic = forms.ChoiceField(label="What is it about?")
    page_link = forms.CharField(
        required=False, max_length=300, label="Link to the page (optional)",
        help_text="For example the address of the vacancy you are reporting.",
    )
    message = forms.CharField(
        max_length=2000, widget=forms.Textarea(attrs={"rows": 6}),
        help_text="Up to 2,000 characters. Don't include passwords, IC numbers or bank details.",
    )

    def __init__(self, *args, **kwargs):
        from .models import SupportTopic

        super().__init__(*args, **kwargs)
        self.fields["topic"].choices = [("", "Choose a topic"), *SupportTopic.choices]

    def clean_page_link(self):
        link = self.cleaned_data["page_link"].strip()
        if link and not link.startswith(("/", "http://", "https://")):
            raise forms.ValidationError("Enter a web address starting with https:// or leave this empty.")
        return link
