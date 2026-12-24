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
def skill_name(name):
    """The official way to write a common skill: 'rest api' -> 'REST API'. Other names stay as they are."""
    from apps.core.skills import OFFICIAL_NAMES

    return OFFICIAL_NAMES.get(name.lower(), name)


@register.filter
def split_skills(text):
    """'Python, Django, SQL' -> ['Python', 'Django', 'SQL'] for showing skills as a list."""
    from apps.core.skills import clean_skills_text

    return clean_skills_text(text or "")


# ---- Display helpers for the job and company cards (presentation only: they don't change any data) ----------

@register.filter
def ago(value):
    """A date or datetime as "Today", "Yesterday", "3 days ago", "2 weeks ago" or "5 months ago" (Malaysia time)."""
    from django.utils import timezone

    if not value:
        return ""
    day = timezone.localtime(value).date() if hasattr(value, "hour") else value
    days = (timezone.localdate() - day).days
    if days <= 0:
        return "Today"
    if days == 1:
        return "Yesterday"
    if days < 7:
        return f"{days} days ago"
    if days < 30:
        weeks = days // 7
        return f"{weeks} week{'s' if weeks > 1 else ''} ago"
    months = days // 30
    return f"{months} month{'s' if months > 1 else ''} ago"


@register.filter
def days_until(value):
    """Whole days from today to a date (0 = today, negative = past)."""
    from django.utils import timezone

    return (value - timezone.localdate()).days if value else None


@register.filter
def tone(name):
    """A colour group 1-6 picked from a name, so each company's letter tile keeps the same colour everywhere."""
    text = str(name or "?").strip().upper()
    return (sum(ord(ch) for ch in text[:12]) % 6) + 1
