"""Numbers for the dashboard charts and breakdown tiles, shared by the Admin and Employer dashboards.

Each dashboard has the same time range buttons (All, 1 year, 1 month, 1 week). The page receives every range at
once (as JSON), so switching range needs no reload.
"""
from datetime import timedelta

from django.utils import timezone

RANGES = ("all", "year", "month", "week")   # the time range buttons, in order ("all" is shown first)


def local_dates(datetimes):
    """Date and time values -> their dates in Malaysian time."""
    return [timezone.localtime(moment).date() for moment in datetimes]


def _month_start(day):
    return day.replace(day=1)


def _add_month(day):
    return (day.replace(day=28) + timedelta(days=4)).replace(day=1)


def buckets(range_name, today, first_day):
    """The periods a chart is split into for a time range: (start dates, labels, unit text, first day counted).

    week: the last 7 days, one bar per day.          month: the last 30 days, one bar per week.
    year: the last 12 months, one bar per month.
    all: everything since the first record. How it is split depends on how long ago that was, so a young
         system still gets a useful chart: under 2 weeks -> per day (at least 7 days), under 4 months ->
         per week (at least 5 weeks), otherwise per month.
    """
    if range_name == "week":
        starts = [today - timedelta(days=6 - i) for i in range(7)]
        return starts, [f"{d.day} {d:%b}" for d in starts], "per day", starts[0]
    if range_name == "month":
        first = today - timedelta(days=29)
        starts = [first + timedelta(days=7 * i) for i in range(5)]
        return starts, [f"{d.day} {d:%b}" for d in starts], "per week", first
    if range_name == "year":
        month = _month_start(today)
        starts = []
        for _ in range(12):
            starts.insert(0, month)
            month = _month_start(month - timedelta(days=1))
        return starts, [f"{d:%b}" for d in starts], "per month", starts[0]
    span = (today - first_day).days
    if span < 14:
        first = min(first_day, today - timedelta(days=6))
        starts = [first + timedelta(days=i) for i in range((today - first).days + 1)]
        return starts, [f"{d.day} {d:%b}" for d in starts], "per day", first
    if span < 120:
        weeks = max(5, span // 7 + 1)                          # 7-day blocks ending today
        first = today - timedelta(days=7 * weeks - 1)
        starts = [first + timedelta(days=7 * i) for i in range(weeks)]
        return starts, [f"{d.day} {d:%b}" for d in starts], "per week", first
    month, starts = _month_start(first_day), []
    while month <= today:
        starts.append(month)
        month = _add_month(month)
    many_years = starts[0].year != today.year
    return starts, [f"{d:%b %Y}" if many_years else f"{d:%b}" for d in starts], "per month", starts[0]


def _count_into(dates, starts):
    """How many dates fall in each period (each period runs from its start to the next one's start)."""
    counts = [0] * len(starts)
    for day in dates:
        for i in range(len(starts) - 1, -1, -1):
            if day >= starts[i]:
                counts[i] += 1
                break
    return counts


def chart_ranges(dates, added, extra=None):
    """Every time range's chart data.

    dates: {series name: [dates]} - each series is counted per period.
    added: {tile key: [series names]} - the "+N in this period" under each tile adds up these series.
    extra: optional function(since, today) -> dict merged into each range (for charts that are not per period).
    """
    today = timezone.localdate()
    first_day = min((day for values in dates.values() for day in values), default=today)
    ranges = {}
    for name in RANGES:
        starts, labels, unit, since = buckets(name, today, first_day)
        series = {key: _count_into([d for d in values if since <= d <= today], starts) for key, values in dates.items()}
        ranges[name] = {
            "labels": labels, "unit": unit, "series": series,
            "added": {key: sum(sum(series[s]) for s in names) for key, names in added.items()},
        }
        if extra:
            ranges[name].update(extra(since, today))
    return {"ranges": ranges}


def tile(key, title, url, parts, query=""):
    """A breakdown tile: its total, and parts given as (label, count, colour) in the site's badge colours."""
    parts = [{"label": label, "count": count, "colour": colour} for label, count, colour in parts]
    return {"key": key, "title": title, "url": url, "query": query, "parts": parts,
            "total": sum(part["count"] for part in parts)}
