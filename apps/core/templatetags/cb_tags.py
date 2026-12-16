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
def score_colour(score):
    """Bootstrap colour for a 0-100 score."""
    try:
        score = int(score)
    except (TypeError, ValueError):
        return "secondary"
    return "success" if score >= 70 else "warning" if score >= 50 else "danger"


@register.simple_tag(takes_context=True)
def query_with(context, **kwargs):
    """Keep the current filters when changing page: href="?{% query_with page=3 %}"."""
    query = context["request"].GET.copy()
    for key, value in kwargs.items():
        query[key] = value
    return query.urlencode()
