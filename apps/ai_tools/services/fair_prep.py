"""F18 Prepare for Career Fair with AI."""
from datetime import datetime, timedelta


from apps.career_fairs.models import FairStatus
from apps.career_fairs.services import approved_participants
from apps.jobs.models import JobPosting

from ..models import AIFeature, FairPlan
from .providers import call_ai
from .recommendations import candidate_payload

BOOTH_VISIT_MINUTES = 20
MAX_BOOTH_VISITS = 8


def can_prepare(registration):
    """REQ_F113: only for a fair the job seeker registered for, until the fair ends, and not cancelled."""
    fair = registration.fair
    return fair.status == FairStatus.PUBLISHED and not fair.has_ended


def _employer_payload(participation):
    vacancies = JobPosting.objects.visible().filter(id__in=participation.linked_vacancies.all())  # REQ_F115
    return {"id": participation.id, "company": participation.company.company_name,
            "booth_purpose": participation.booth_purpose, "roles_offered": participation.roles_offered,
            "required_skills": participation.required_skills, "field_of_study": participation.field_of_study,
            "vacancies": [{"title": v.title, "skills": v.skills_required} for v in vacancies]}


def _session_payload(session):
    return {"id": session.id, "title": session.title, "type": session.session_type, "topics": session.topics,
            "start": session.start_time.strftime("%H:%M"), "end": session.end_time.strftime("%H:%M")}


def build_schedule(fair, employers, sessions):
    """REQ_F119: sessions at their fixed times, booth visits placed in the free time between them."""
    def at(time_value):
        return datetime.combine(fair.date, time_value)

    busy = sorted((at(s["start_time"]), at(s["end_time"]), s) for s in sessions)
    items = [{"start": start, "end": end, "kind": "session", "title": s["title"], "detail": s["location"]}
             for start, end, s in busy]
    fair_end = at(fair.end_time)
    visit = timedelta(minutes=BOOTH_VISIT_MINUTES)

    def next_free_slot(start):
        while start + visit <= fair_end:
            clash = next((b for b in busy if start < b[1] and start + visit > b[0]), None)
            if clash is None:
                return start
            start = clash[1]  # jump to the end of the session and try again
        return None

    cursor = at(fair.start_time)
    for employer in employers[:MAX_BOOTH_VISITS]:
        cursor = next_free_slot(cursor)
        if cursor is None:
            break
        items.append({"start": cursor, "end": cursor + visit, "kind": "booth",
                      "title": f"Visit {employer['company']}", "detail": f"Booth {employer['booth_number']}"})
        cursor += visit
    items.sort(key=lambda item: item["start"])
    return [{**item, "start": item["start"].strftime("%H:%M"), "end": item["end"].strftime("%H:%M")}
            for item in items]


def generate_plan(registration, goals):
    """Create or regenerate the plan (REQ_F114 - REQ_F121). Raises AIUnavailable."""
    fair = registration.fair
    profile = registration.job_seeker
    participations = list(approved_participants(fair))
    sessions = list(fair.sessions.all())
    employer_data = [_employer_payload(p) for p in participations]
    session_data = [_session_payload(s) for s in sessions]

    result, provider = call_ai(AIFeature.FAIR_PREP, "fair_plan", candidate_payload(profile), goals,
                               employer_data, session_data)

    by_participation = {p.id: p for p in participations}
    employers = []
    for item in sorted(result["employers"], key=lambda e: -e["score"]):  # REQ_F116: highest match first
        p = by_participation[item["id"]]
        employers.append({**item, "company": p.company.company_name, "booth_number": p.booth_number,
                          "booth_purpose": p.get_booth_purpose_display(), "roles_offered": p.roles_offered,
                          "limited_information": not p.is_complete})  # REQ_F121
    by_session = {s.id: s for s in sessions}
    chosen_sessions = sorted((by_session[item["id"]] for item in result["sessions"]), key=lambda s: s.start_time)
    reasons = {item["id"]: item["reason"] for item in result["sessions"]}
    session_rows = [{"id": s.id, "title": s.title, "type": s.get_session_type_display(), "location": s.location,
                     "start_time": s.start_time, "end_time": s.end_time, "reason": reasons[s.id]}
                    for s in chosen_sessions]

    schedule = build_schedule(fair, employers, session_rows)
    plan_data = {
        "summary": result["summary"], "employers": employers, "schedule": schedule,
        "sessions": [{**row, "start_time": row["start_time"].strftime("%H:%M"),
                      "end_time": row["end_time"].strftime("%H:%M")} for row in session_rows],
    }
    plan, _ = FairPlan.objects.update_or_create(registration=registration, defaults={
        "goals": goals, "plan": plan_data, "provider": provider})
    return plan


def plan_is_outdated(plan):
    """True if the fair, its agenda or an employer's fair details changed after the plan was made."""
    fair = plan.registration.fair
    return (fair.updated_at > plan.generated_at
            or fair.participations.filter(updated_at__gt=plan.generated_at).exists())
