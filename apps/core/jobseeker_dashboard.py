"""What the job seeker dashboard shows: next steps, applications, resume score, career fairs and recommended jobs.

Everything here reads data that is already saved. Nothing on the dashboard waits for the AI.
"""
from datetime import time, timedelta

from django.urls import reverse
from django.utils import timezone

from apps.ai_tools.services.fair_prep import plan_is_outdated
from apps.ai_tools.services.recommendations import has_enough_information, saved_recommendations, update_state
from apps.applications.models import ApplicationStatusHistory
from apps.applications.services import with_new_message_flag
from apps.career_fairs.models import FairStatus
from apps.jobs.models import JobPosting

CLOSING_SOON = timedelta(days=7)
PLAN_FROM_DAYS = 30  # remind about a fair plan from this many days before the fair


def in_days(days):
    return "today" if days == 0 else "tomorrow" if days == 1 else f"in {days} days"


def coming_interviews(history):
    """The coming interviews in these status changes, the first one first, each with .when as text (", 28 Dec, 10:00").

    Only the latest interview of an application counts, because the employer may have moved it.
    """
    latest = {}
    for change in (history.filter(interview_date__isnull=False, application__status="shortlisted")
                   .select_related("application__job__employer", "application__applicant__user").order_by("changed_at", "id")):
        change.when = f", {change.interview_date:%d %b}" + (f", {change.interview_time:%H:%M}" if change.interview_time else "")
        change.days_left = (change.interview_date - timezone.localdate()).days
        latest[change.application_id] = change
    return sorted((c for c in latest.values() if c.days_left >= 0),
                  key=lambda c: (c.interview_date, c.interview_time or time.max, c.id))


def career_fairs(profile):
    """The next three fairs, each with days_left and the saved plan. The first one also gets its first three stops."""
    today = timezone.localdate()
    registrations = list(profile.fair_registrations.select_related("fair", "job_seeker", "plan")
                         .filter(fair__status=FairStatus.PUBLISHED, fair__date__gte=today)
                         .order_by("fair__date", "fair__start_time")[:3])
    for registration in registrations:
        registration.days_left = (registration.fair.date - today).days
        registration.saved_plan = getattr(registration, "plan", None)
    if registrations and registrations[0].saved_plan:
        first = registrations[0]
        first.plan_outdated = plan_is_outdated(first.saved_plan)
        first.stops = [row for row in first.saved_plan.plan.get("schedule", []) if row["kind"] in ("booth", "session")][:3]
    return registrations


def resume_scores(profile):
    """The latest resume analysis and the two before it. improved is the best score after an AI improvement, if higher."""
    analyses = list(profile.analyses.prefetch_related("verified_resumes")[:3])
    for analysis in analyses:
        best = max((v.new_score for v in analysis.verified_resumes.all() if v.new_score is not None), default=None)
        analysis.improved = best if best is not None and best > analysis.overall_score else None
    return {"latest": analyses[0], "earlier": analyses[1:]} if analyses else None


def recommendations(profile, ai):
    """None if the feature is off, or what the Recommended for you box needs."""
    if not ai.recommendation_enabled:
        return None
    if not has_enough_information(profile):
        return {"needs_profile": True}
    saved = saved_recommendations(profile)
    return {"state": update_state(profile), "saved": saved, "top": saved["results"][:3] if saved else []}


def next_steps(profile, ai, fairs, resume):
    """Things to do now, the most urgent first: [{icon, title, text, url}, ...].

    Every kind of task gives at most one card, however many there are ("3 interviews coming up"), so the list stays short.
    """
    steps, today = [], timezone.localdate()

    def add(icon, title, text, url):
        steps.append({"icon": icon, "title": title, "text": text, "url": url})

    interviews = coming_interviews(ApplicationStatusHistory.objects.filter(application__applicant=profile))
    if interviews:
        first = interviews[0]
        job = first.application.job
        details = f"{job.title} at {job.employer.company_name}{first.when}"
        if len(interviews) == 1:
            add("bi-calendar-check", f"Interview {in_days(first.days_left)}", details,
                reverse("applications:history", args=[first.application_id]))
        else:
            add("bi-calendar-check", f"{len(interviews)} interviews coming up", f"First {in_days(first.days_left)}: {details}",
                f"{reverse('applications:my_applications')}?status=shortlisted")

    # The message about an interview is already covered by the card above
    unread = list(with_new_message_flag(profile.applications.select_related("job__employer")).filter(has_new_message=True)
                  .exclude(id__in=[i.application_id for i in interviews]).order_by("-updated_at"))
    if len(unread) == 1:
        add("bi-chat-left-text", f"New message from {unread[0].job.employer.company_name}", f"About {unread[0].job.title}",
            reverse("applications:history", args=[unread[0].id]))
    elif unread:
        add("bi-chat-left-text", f"{len(unread)} new messages from employers", f"Latest: {unread[0].job.title}",
            reverse("applications:my_applications"))

    closing = list(JobPosting.objects.visible().filter(saved_by__job_seeker=profile, closing_date__lte=today + CLOSING_SOON)
                   .exclude(applications__applicant=profile).select_related("employer").order_by("closing_date", "id"))
    if closing:
        first, days = closing[0], (closing[0].closing_date - today).days
        if len(closing) == 1:
            add("bi-bookmark", f"Saved job closes {in_days(days)}", f"{first.title} at {first.employer.company_name}",
                reverse("jobs:detail", args=[first.id]))
        else:
            add("bi-bookmark", f"{len(closing)} saved jobs close soon", f"{first.title} is first, {in_days(days)}", reverse("jobs:saved"))

    if fairs and ai.fair_prep_enabled and fairs[0].days_left <= PLAN_FROM_DAYS:
        fair, url = fairs[0], reverse("ai_tools:fair_prep", args=[fairs[0].id])
        if fair.saved_plan is None:
            add("bi-map", "Plan your career fair", f"{fair.fair.name} is {in_days(fair.days_left)}", url)
        elif fair.plan_outdated:
            add("bi-arrow-repeat", "Update your fair plan", f"Your profile or {fair.fair.name} has changed", url)
        elif fair.days_left <= 3:
            add("bi-map", f"Career fair {in_days(fair.days_left)}", f"Check your plan for {fair.fair.name}", url)

    if ai.analysis_enabled:
        latest = resume["latest"] if resume else None
        versions = list(latest.verified_resumes.all()) if latest else []
        pending = len(versions[0].pending_flags) if versions else 0
        if latest is None:
            if profile.profile_resume:
                add("bi-file-earmark-bar-graph", "Check your resume", "See how well it matches a job you want",
                    reverse("ai_tools:analyse"))
        elif pending:
            add("bi-flag", "Finish your improved resume", f"{pending} item{'' if pending == 1 else 's'} to check before you can download it",
                reverse("ai_tools:verified_detail", args=[versions[0].id]))
        elif latest.overall_score < ai.resume_threshold and not versions:
            add("bi-magic", "Improve your resume", f"It scored {latest.overall_score} out of 100 for {latest.job_title}",
                reverse("ai_tools:analysis_detail", args=[latest.id]))
    return steps


def summary_line(in_progress, fairs):
    """One sentence under the welcome title: "2 applications in progress. Your next career fair is in 18 days."."""
    parts = []
    if in_progress:
        parts.append(f"{in_progress} application{'' if in_progress == 1 else 's'} in progress.")
    if fairs:
        parts.append(f"Your next career fair is {in_days(fairs[0].days_left)}.")
    return " ".join(parts) or "Your job search at a glance."
