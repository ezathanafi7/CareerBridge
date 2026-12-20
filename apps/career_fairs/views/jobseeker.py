"""F11 Register for Career Fair (job seekers). The fair list and details are also open to visitors and employers."""
from datetime import timezone as dt_timezone

from django.contrib import messages
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.services import get_jobseeker_profile
from apps.core.decorators import jobseeker_required

from ..forms import PublicFairFilterForm, RegistrationFilterForm
from ..models import CareerFair, FairRegistration, FairStatus
from ..services import (RegistrationError, approved_participants, filter_by_mode, register_job_seeker,
                        search_upcoming_fairs)


def fair_list(request):
    form = PublicFairFilterForm(request.GET or None)
    fairs = search_upcoming_fairs(form.cleaned_data if form.is_valid() else {})
    return render(request, "career_fairs/fair_list.html", {"fairs": fairs, "form": form})


def fair_detail(request, id):
    fair = get_object_or_404(CareerFair, id=id)
    user = request.user
    if fair.status == FairStatus.DRAFT and not (user.is_authenticated and user.is_portal_admin):
        raise Http404
    context = {"fair": fair, "participants": approved_participants(fair), "sessions": fair.sessions.all()}
    if user.is_authenticated and user.is_job_seeker:
        context["registration"] = fair.registrations.filter(job_seeker__user=user).first()
    elif user.is_authenticated and user.is_employer:
        context["participation"] = fair.participations.filter(company__user=user).first()
    return render(request, "career_fairs/fair_detail.html", context)


@jobseeker_required
@require_POST
def register(request, id):
    fair = get_object_or_404(CareerFair, id=id)
    try:
        register_job_seeker(fair, get_jobseeker_profile(request.user))
    except RegistrationError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"You are registered for {fair.name}.")
    return redirect("career_fairs:detail", id=fair.id)


@jobseeker_required
def my_registrations(request):
    """The job seeker's fairs: Upcoming by default, or Past, Cancelled or All with ?status=; search, type and sort."""
    today = timezone.localdate()
    registrations = FairRegistration.objects.filter(job_seeker__user=request.user).select_related("fair")
    data = request.GET.copy()
    if data.get("status") not in {value for value, _ in RegistrationFilterForm.WHEN_CHOICES}:
        data["status"] = "upcoming"
    if not data.get("sort"):   # upcoming fairs: the next one first; past or cancelled: the latest first
        data["sort"] = "soonest" if data["status"] == "upcoming" else "latest"
    form = RegistrationFilterForm(data)
    filters = form.cleaned_data if form.is_valid() else {"status": "upcoming", "sort": "soonest"}
    shown = {
        "upcoming": registrations.filter(fair__status=FairStatus.PUBLISHED, fair__date__gte=today),
        "past": registrations.filter(fair__status=FairStatus.PUBLISHED, fair__date__lt=today),
        "cancelled": registrations.filter(fair__status=FairStatus.CANCELLED),
    }.get(filters["status"], registrations)
    keyword = (filters.get("q") or "").strip()
    if keyword:
        shown = shown.filter(Q(fair__name__icontains=keyword) | Q(fair__venue__icontains=keyword))
    shown = filter_by_mode(shown, filters.get("mode"), prefix="fair__")
    order = ("fair__date", "fair__start_time") if filters.get("sort") == "soonest" else ("-fair__date", "-fair__start_time")
    shown = list(shown.order_by(*order))
    for registration in shown:
        registration.days_left = (registration.fair.date - today).days  # for "Today", "Tomorrow", "In 5 days"
    return render(request, "career_fairs/my_registrations.html", {
        "form": form, "registrations": shown, "has_any": registrations.exists(), "today": today,
    })


@jobseeker_required
@require_POST
def cancel_registration(request, id):
    registration = get_object_or_404(FairRegistration.objects.select_related("fair"),
                                     id=id, job_seeker__user=request.user)
    if not registration.fair.is_before_fair_date:  # REQ_F066
        messages.error(request, "A registration can only be cancelled before the fair date.")
    else:
        registration.delete()
        messages.success(request, f"Your registration for {registration.fair.name} has been cancelled.")
    return redirect("career_fairs:my_registrations")


def fair_calendar(request, id):
    """Add to calendar: an .ics file (RFC 5545) for a published fair, readable by Google, Outlook and Apple Calendar."""
    fair = get_object_or_404(CareerFair, id=id, status=FairStatus.PUBLISHED)
    location = fair.venue or fair.virtual_link or "Online"
    detail_url = request.build_absolute_uri(reverse("career_fairs:detail", args=[fair.id]))

    def text(value):  # escape characters that have a meaning in .ics files
        return (value or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")

    def utc(moment):
        return moment.astimezone(dt_timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//CareerBridge//Career fairs//EN", "CALSCALE:GREGORIAN",
        "BEGIN:VEVENT",
        f"UID:careerbridge-fair-{fair.id}@{request.get_host()}",
        f"DTSTAMP:{utc(timezone.now())}",
        f"DTSTART:{utc(fair.starts_at)}",
        f"DTEND:{utc(fair.ends_at)}",
        f"SUMMARY:{text(fair.name)}",
        f"LOCATION:{text(location)}",
        f"DESCRIPTION:{text(fair.description[:500])}\\n\\nDetails and agenda: {text(detail_url)}",
        f"URL:{detail_url}",
        "END:VEVENT", "END:VCALENDAR",
    ]
    response = HttpResponse("\r\n".join(lines) + "\r\n", content_type="text/calendar; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="careerbridge-fair-{fair.id}.ics"'
    return response
