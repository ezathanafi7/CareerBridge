"""Small template helpers used across all modules.  Load with {% load cb_tags %}."""
from django import template

register = template.Library()

BADGE_COLOURS = {
    # applications
    "pending": "warning", "shortlisted": "info", "accepted": "success", "rejected": "danger",
    # job postings
    "draft": "secondary", "published": "success", "closed": "dark", "hidden": "danger", "expired": "secondary",
    # career fairs
    "upcoming": "primary", "ongoing": "success", "completed": "secondary", "cancelled": "danger",
    # fair participation
    "approved": "success",
}


@register.inclusion_tag("includes/status_badge.html")
def status_badge(value, label=None):
    """{% status_badge application.status application.get_status_display %} -> coloured badge."""
    key = str(value).lower()
    return {"colour": BADGE_COLOURS.get(key, "secondary"), "label": label or str(value).title()}


@register.filter
def status_tone(value):
    """Colour name for a status: the same colour as its badge; All ("") uses the brand teal."""
    return BADGE_COLOURS.get(str(value).lower(), "accent") if value else "accent"


@register.filter
def score_colour(score):
    """Bootstrap colour for a 0-100 score."""
    try:
        score = int(score)
    except (TypeError, ValueError):
        return "secondary"
    return "success" if score >= 70 else "warning" if score >= 50 else "danger"


@register.simple_tag(takes_context=True)
def tab_url(context, param, value):
    """Address of a tab: keeps the other filters (search, role), sets or clears this one, back to page 1."""
    request = context["request"]
    query = request.GET.copy()
    query.pop("page", None)
    if value:
        query[param] = value
    else:
        query.pop(param, None)
    return f"{request.path}?{query.urlencode()}" if query else request.path


@register.simple_tag(takes_context=True)
def query_with(context, **kwargs):
    """Keep the current filters when changing page: href="?{% query_with page=3 %}"."""
    query = context["request"].GET.copy()
    for key, value in kwargs.items():
        query[key] = value
    return query.urlencode()


@register.simple_tag
def errored_fields(form):
    """The visible fields of a form that have errors, for the error summary (includes/form_errors.html)."""
    if not form or not getattr(form, "errors", None):
        return []
    return [field for field in form.visible_fields() if field.errors]


@register.filter
def split_skills(text):
    """'Python, Django, SQL' -> ['Python', 'Django', 'SQL'] for showing skills as a list."""
    from apps.core.skills import clean_skills_text

    return clean_skills_text(text or "")
