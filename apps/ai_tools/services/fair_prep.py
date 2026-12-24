"""F18 Prepare for Career Fair with AI.

1. fair_labels: the AI reads each session and booth once and saves what it is about.
2. fair_rules: fixed rules score the booths, choose the talks and make the timetable.
3. The AI writes the advice for the booths and talks that were chosen.
So the same goals, profile and fair always give the same plan (REQ_F114 - REQ_F121).
"""
import hashlib
import json

from apps.career_fairs.models import FairStatus
from apps.career_fairs.services import approved_participants
from apps.core.skills import clean_skills_text, without_typos
from apps.jobs.models import JobPosting

from ..models import AIFeature, FairGoal, FairPlan
from . import fair_rules as rules
from .fair_labels import item_key, labels_for, read_new_items
from .providers import AIUnavailable, call_ai
from .recommendations import candidate_payload

MAX_EXTRA = 8  # booths listed under "If you have extra time"; the rest go to "Other employers"


def can_prepare(registration):
    """REQ_F113: only for a fair the job seeker registered for, until the fair ends, and not cancelled."""
    fair = registration.fair
    return fair.status == FairStatus.PUBLISHED and not fair.has_ended


def _booth_item(participation):
    """The part of a booth that says what it is about: this is what the AI reads."""
    return {"kind": "booth", "purpose": participation.booth_purpose, "roles": participation.roles_offered}


def _session_item(session):
    return {"kind": "session", "title": session.title, "type": session.session_type, "topics": session.topics}


def _booth(participation, labels):
    vacancies = JobPosting.objects.visible().filter(id__in=participation.linked_vacancies.all())  # REQ_F115
    skills = ", ".join([participation.required_skills, *(v.skills_required for v in vacancies.order_by("id"))])
    return {"id": participation.id, "company": participation.company.company_name,
            "booth_number": participation.booth_number, "booth_purpose": participation.get_booth_purpose_display(),
            "roles_offered": participation.roles_offered, "field_of_study": participation.field_of_study,
            "skills": clean_skills_text(without_typos(skills)), "limited_information": not participation.is_complete,
            "label": labels[item_key(_booth_item(participation))]}


def _session(session, labels):
    return {"id": session.id, "title": session.title, "type": session.get_session_type_display(),
            "topics": session.topics, "location": session.location, "start": session.start_time.strftime("%H:%M"),
            "end": session.end_time.strftime("%H:%M"), "label": labels[item_key(_session_item(session))]}


def _facts(registration, goals):
    """Everything the plan is made from: ({goals, candidate, fair, booths, sessions}, True if the AI read the fair)."""
    fair = registration.fair
    participations, sessions = list(approved_participants(fair)), list(fair.sessions.all())
    labels, all_read = labels_for([*map(_booth_item, participations), *map(_session_item, sessions)])
    return {"version": rules.RULES_VERSION, "goals": [goal for goal in FairGoal.values if goal in goals],
            "candidate": candidate_payload(registration.job_seeker),
            "start": fair.start_time.strftime("%H:%M"), "end": fair.end_time.strftime("%H:%M"),
            "booths": [_booth(p, labels) for p in participations],
            "sessions": [_session(s, labels) for s in sessions]}, all_read


def _facts_key(facts):
    return hashlib.sha256(json.dumps(facts, sort_keys=True).encode()).hexdigest()


def _names(skills, limit=3):
    skills = skills[:limit]
    return " and ".join([", ".join(skills[:-1]), skills[-1]] if len(skills) > 1 else skills)


def _booth_reason(booth):
    if not booth["skills"]:
        return "This employer hasn't listed the skills they want, so ask what they look for."
    if not booth["matched"]:
        return f"They look for {_names(booth['missing'])}. Ask which skill to learn first."
    has = f"You already have {_names(booth['matched'])}."
    return f"{has} They also look for {_names(booth['missing'])}." if booth["missing"] else f"{has} That is everything they ask for."


def _session_reason(session):
    if session["covers"]:
        return f"Covers {_names(session['covers'])}, which you don't have yet and your suggested employers ask for."
    return f"A strong fit for your goal: {_names([FairGoal(goal).label for goal in session['strong']])}."


def decide_plan(facts):
    """The whole plan by the fixed rules, without the AI's advice."""
    candidate, goals, sessions = facts["candidate"], facts["goals"], facts["sessions"]
    about = f"{candidate['skills']}\n{candidate['resume_text']}"
    suggested, others = rules.rank_booths(facts["booths"], about, candidate["field_of_study"], goals)
    gaps = rules.skill_gaps(suggested[:rules.MAX_BOOTHS])
    talks = rules.choose_talks(sessions, goals, [skill for skill, _ in gaps], about, facts["start"], facts["end"])
    schedule, visited = rules.build_schedule(facts["start"], facts["end"], suggested, talks)

    def booth_row(booth):
        return {"id": booth["id"], "company": booth["company"], "booth_number": booth["booth_number"],
                "booth_purpose": booth["booth_purpose"], "roles_offered": booth["roles_offered"],
                "limited_information": booth["limited_information"], "score": booth["score"], "parts": booth["parts"],
                "group": booth["group"], "highlight_skills": booth["matched"][:10], "skill_gaps": booth["missing"][:10],
                "reason": _booth_reason(booth), "advice": ""}

    chosen_ids = {talk["id"] for talk in talks}
    to_learn = []
    for skill, count in gaps[:6]:
        covering = sorted((s for s in sessions if rules.teaches(s, skill)), key=lambda s: (s["id"] not in chosen_ids, s["start"]))
        session = covering[0] if covering else None
        to_learn.append({"skill": skill, "employers": count, "session": session and session["title"],
                         "start": session and session["start"], "in_plan": bool(session) and session["id"] in chosen_ids})
    booths = [booth_row(b) for b in suggested if b["id"] in visited]
    waiting = [b for b in suggested if b["id"] not in visited]
    talk_count = f"{len(talks)} session{'' if len(talks) == 1 else 's'}"
    return {
        "employers": booths,
        "extra": [booth_row(b) for b in waiting[:MAX_EXTRA]],
        "others": [booth_row(b) for b in [*waiting[MAX_EXTRA:], *others]],
        "sessions": [{"id": t["id"], "title": t["title"], "type": t["type"], "location": t["location"],
                      "start_time": t["start"], "end_time": t["end"], "covers": t["covers"],
                      "reason": _session_reason(t)} for t in talks],
        "schedule": schedule, "skills_to_learn": to_learn,
        "summary": (f"Visit {len(booths)} booth{'' if len(booths) == 1 else 's'}, starting with {booths[0]['company']}, "
                    f"and attend {talk_count}.") if booths else "",
    }


def _add_advice(plan, candidate, goals):
    """Let the AI write the summary and what to say or ask at each chosen booth. Returns the provider, or "" if busy."""
    booths = [{"id": e["id"], "company": e["company"], "purpose": e["booth_purpose"], "roles": e["roles_offered"],
               "candidate_has": e["highlight_skills"], "candidate_misses": e["skill_gaps"]} for e in plan["employers"]]
    sessions = [{"title": s["title"], "covers": s["covers"]} for s in plan["sessions"]]
    if not booths:
        return ""
    try:
        advice, provider = call_ai(AIFeature.FAIR_PREP, "fair_advice", candidate,
                                   [FairGoal(goal).label for goal in goals], booths, sessions)
    except AIUnavailable:
        return ""
    for employer in plan["employers"]:
        employer["advice"] = advice["booths"].get(employer["id"], "")
    plan["summary"] = advice["summary"] or plan["summary"]
    return provider


def generate_plan(registration, goals):
    """(plan, changed). Makes the plan, or returns the saved one if nothing it is made from has changed.

    When the AI is busy the plan is still made, from the types of the sessions and booths and without advice. It is marked
    as basic, and the next press of the button tries the AI again.
    """
    fair = registration.fair
    items = [*map(_booth_item, approved_participants(fair)), *map(_session_item, fair.sessions.all())]
    ai_available = read_new_items(items)
    facts, all_read = _facts(registration, goals)
    key = _facts_key(facts)
    saved = FairPlan.objects.filter(registration=registration).first()
    if saved and saved.facts_key == key and not saved.is_basic:
        return saved, False

    plan_data = decide_plan(facts)
    provider = _add_advice(plan_data, facts["candidate"], facts["goals"]) if ai_available else ""
    needs_advice = bool(plan_data["employers"])
    plan, _ = FairPlan.objects.update_or_create(registration=registration, defaults={
        "goals": facts["goals"], "plan": plan_data, "provider": provider, "facts_key": key,
        "is_basic": not all_read or (needs_advice and not provider)})
    return plan, True


def plan_is_outdated(plan):
    """True if the fair, its agenda, an employer's fair details or the student's profile changed after the plan was made."""
    facts, _ = _facts(plan.registration, plan.goals)
    return _facts_key(facts) != plan.facts_key


def journey(plan_data):
    """The day for the page: [{"id": "morning", "label": "Morning", "stops": [...]}, ...] with everything about a stop.

    The timetable rows are in the same order as the employers and the sessions of the plan, so each row takes the next one.
    """
    employers, sessions = iter(plan_data.get("employers", [])), iter(plan_data.get("sessions", []))
    parts, number = [], 0
    schedule = plan_data.get("schedule", [])
    lunch = next((row["start"] for row in schedule if row["kind"] == "lunch"), "12:00")
    for row in schedule:
        stop = {**row, "minutes": rules.minutes_of(row)}
        if row["kind"] == "booth":
            number += 1
            stop.update(number=number, booth=next(employers, None))
        elif row["kind"] == "session":
            stop.update(session=next(sessions, None))
        part = ("morning", "Morning") if row["start"] < lunch else ("afternoon", "Afternoon")
        if not parts or parts[-1]["id"] != part[0]:
            parts.append({"id": part[0], "label": part[1], "stops": []})
        parts[-1]["stops"].append(stop)
    return parts
