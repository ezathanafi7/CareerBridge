"""The "What to do next" cards of the employer dashboard."""
from datetime import timedelta

from django.db.models import Count, Min
from django.urls import reverse
from django.utils import timezone

from apps.applications.models import Application, ApplicationStatusHistory
from apps.career_fairs.models import FairStatus, ParticipationStatus
from apps.jobs.models import JobStatus

from .jobseeker_dashboard import CLOSING_SOON, coming_interviews, in_days

INTERVIEW_SOON = 3  # days


def next_steps(company):
    """Things to do now, the most urgent first, one card for each kind of task: [{icon, title, text, url}, ...]."""
    steps, today = [], timezone.localdate()

    def add(icon, title, text, url):
        steps.append({"icon": icon, "title": title, "text": text, "url": url})

    if not company.is_complete:  # needed before a vacancy can be posted
        add("bi-building", "Complete your company profile", "Add a description, contact email and location to post vacancies",
            reverse("accounts:company"))

    interviews = [i for i in coming_interviews(ApplicationStatusHistory.objects.filter(application__job__employer=company))
                  if i.days_left <= INTERVIEW_SOON]
    if interviews:
        first = interviews[0]
        details = f"{first.application.applicant.full_name} for {first.application.job.title}{first.when}"
        if len(interviews) == 1:
            add("bi-calendar-check", f"Interview {in_days(first.days_left)}", details,
                reverse("applications:applicant_detail", args=[first.application_id]))
        else:
            add("bi-calendar-check", f"{len(interviews)} interviews in the next {INTERVIEW_SOON} days", f"First: {details}",
                f"{reverse('applications:received')}?status=shortlisted")

    postings = company.job_postings.all()
    waiting = (Application.objects.filter(job__employer=company, status="pending")
               .aggregate(count=Count("id"), first=Min("submitted_at")))
    if waiting["count"]:
        days = (today - timezone.localdate(waiting["first"])).days
        add("bi-people", f"{waiting['count']} applicant{'' if waiting['count'] == 1 else 's'} to review",
            f"Waiting for up to {days} day{'' if days == 1 else 's'}" if days else "Received today",
            f"{reverse('applications:received')}?status=pending&sort=oldest")

    closing = list(postings.visible().filter(closing_date__lte=today + CLOSING_SOON).order_by("closing_date"))
    if len(closing) == 1:
        job = closing[0]
        count = job.applications.count()
        add("bi-hourglass-split", f"Vacancy closes {in_days((job.closing_date - today).days)}",
            f"{job.title}, {count} application{'' if count == 1 else 's'} so far", reverse("applications:job_applicants", args=[job.id]))
    elif closing:
        first = closing[0]
        add("bi-hourglass-split", f"{len(closing)} vacancies close soon",
            f"{first.title} is first, {in_days((first.closing_date - today).days)}", reverse("jobs:my_postings"))

    fairs = (company.fair_participations.select_related("fair").exclude(status=ParticipationStatus.REJECTED)
             .filter(fair__status=FairStatus.PUBLISHED, fair__date__gt=today).order_by("fair__date"))
    incomplete = [p for p in fairs if not p.is_complete]
    if len(incomplete) == 1:
        add("bi-shop", "Complete your fair details", f"Help students find your booth at {incomplete[0].fair.name}",
            reverse("career_fairs:edit_participation", args=[incomplete[0].id]))
    elif incomplete:
        add("bi-shop", f"Complete your details for {len(incomplete)} fairs", f"{incomplete[0].fair.name} is first",
            reverse("career_fairs:employer_fairs"))

    if company.is_complete:
        drafts = list(postings.filter(status=JobStatus.DRAFT).order_by("-id"))
        if len(drafts) == 1:
            add("bi-pencil-square", "Publish your draft vacancy", drafts[0].title, reverse("jobs:edit", args=[drafts[0].id]))
        elif drafts:
            add("bi-pencil-square", f"{len(drafts)} draft vacancies", "Job seekers can't see them until you publish them",
                f"{reverse('jobs:my_postings')}?status=draft")
        elif not postings.exists():
            add("bi-plus-lg", "Post your first vacancy", "Job seekers will see it in Find Jobs", reverse("jobs:create"))
    return steps
