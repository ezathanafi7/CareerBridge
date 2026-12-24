"""Fixed rules for the career fair plan (F18): the same goals, profile and fair always give the same plan.

The AI does not score, choose or schedule anything. It reads each agenda session and booth once (fair_labels.py) and
writes the advice (fair_prep.py). Everything in this file is plain calculation, without the database or the AI.
"""
from collections import Counter

from apps.core.skills import job_skills_in, mentioned_in, official_name, skill_key

RULES_VERSION = 3  # raise this after changing a rule, so saved plans are marked as out of date

# Match score of a booth, out of 100
SKILL_POINTS, GOAL_POINTS, FIELD_POINTS = 60, 30, 10
MUST_VISIT, WORTH_VISIT = 70, 40  # from this score
MIN_SUGGESTIONS = 3               # suggested even when their score is low, so a plan is never empty

VISIT_MINUTES, WALK_MINUTES = 20, 5
MAX_BOOTHS, MAX_TALKS = 6, 3

# Rest. Times are in minutes after midnight, like everywhere in the timetable below.
LUNCH_LENGTHS = (60, 45, 30)       # an hour, or shorter when the talks leave less time
LUNCH_FROM, LUNCH_IDEAL, LUNCH_UNTIL = 11 * 60 + 30, 12 * 60 + 30, 14 * 60 + 45
LUNCH_IF_OPEN = (12 * 60, 14 * 60 + 30)  # only if the fair starts before 12:00 and is still open at 14:30
BREAK_MINUTES = 15                 # a short break...
MAX_BUSY_MINUTES = 100             # ...before a visit would make it longer than this without one
MAX_TALKS_IN_A_ROW = 120           # talks without a gap between them, in minutes
FREE_TIME_FROM = 35                # a gap this long is shown as free time instead of a short break

# How well something suits a goal: 2 = strongly, 1 = a little, 0 = not. Used until the AI has read the session or booth.
STRONG = 2
SESSION_TYPE_GOALS = {
    "talk": {"job": 0, "explore": 2, "learn": 1, "network": 0},
    "workshop": {"job": 0, "explore": 0, "learn": 2, "network": 1},
    "panel": {"job": 0, "explore": 2, "learn": 0, "network": 2},
    "resume_clinic": {"job": 2, "explore": 0, "learn": 1, "network": 0},
}
BOOTH_PURPOSE_GOALS = {
    "hiring": {"job": 2, "explore": 1, "learn": 0, "network": 1},
    "internships": {"job": 2, "explore": 1, "learn": 1, "network": 1},
    "graduate_programme": {"job": 2, "explore": 1, "learn": 1, "network": 1},
    "showcase": {"job": 0, "explore": 2, "learn": 1, "network": 1},
}


def basic_label(item):
    """Goals and skills of a session or booth from its type and text only, without the AI."""
    if item["kind"] == "booth":
        return {"goals": dict(BOOTH_PURPOSE_GOALS.get(item["purpose"], BOOTH_PURPOSE_GOALS["showcase"])), "skills": []}
    return {"goals": dict(SESSION_TYPE_GOALS.get(item["type"], SESSION_TYPE_GOALS["talk"])),
            "skills": job_skills_in(f"{item['title']}\n{item['topics']}", any_case=True)}


# ---- Booths ------------------------------------------------------------------------------------------

def score_booth(booth, about, field_of_study, goals):
    """Add the match score, its three parts and the skills the student has and misses to a booth."""
    required = booth["skills"]
    matched = [skill for skill in required if mentioned_in(about, skill)]
    missing = [skill for skill in required if skill not in matched]
    same_field = bool(field_of_study) and booth["field_of_study"] == field_of_study
    fits = dict(booth["label"]["goals"])
    if matched or same_field:
        # "Learn skills" depends on the student: an employer in their area with skills they still miss can tell them what
        # to learn next. Two or more missing skills suit the goal strongly, one a little.
        fits["learn"] = max(fits.get("learn", 0), min(len(missing), STRONG))
    fit = sum(fits.get(goal, 0) for goal in goals) / (STRONG * len(goals))
    parts = {
        # An employer that lists no skills gets half the points: we can't tell
        "skills": round(SKILL_POINTS * (len(matched) / len(required) if required else 0.5)),
        "goals": round(GOAL_POINTS * fit),
        "field": FIELD_POINTS if same_field else 0,
    }
    score = sum(parts.values())
    group = "must" if score >= MUST_VISIT else "worth" if score >= WORTH_VISIT else "other"
    return {**booth, "score": score, "parts": parts, "group": group, "matched": matched, "missing": missing}


def rank_booths(booths, about, field_of_study, goals):
    """(booths to suggest, the others), highest score first. Equal scores are in alphabetical order."""
    ranked = sorted((score_booth(booth, about, field_of_study, goals) for booth in booths),
                    key=lambda b: (-b["score"], b["company"].lower(), b["id"]))
    count = max(MIN_SUGGESTIONS, sum(1 for b in ranked if b["group"] != "other"))
    return ranked[:count], ranked[count:]


def skill_gaps(booths):
    """Skills the student misses, with how many of these booths ask for them: the most wanted first."""
    counts, names = Counter(), {}
    for booth in booths:
        for skill in booth["missing"]:
            key = skill_key(skill)
            counts[key] += 1
            names.setdefault(key, official_name(skill))
    return [(names[key], count) for key, count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))]


# ---- Talks -------------------------------------------------------------------------------------------

def teaches(session, skill):
    """True if the session covers the skill, in the AI's reading of it or in its own title and topics."""
    taught = {skill_key(name) for name in session["label"]["skills"]}
    return skill_key(skill) in taught or mentioned_in(f"{session['title']}\n{session['topics']}", skill)


def _talk_points(session, goals, gaps, about):
    """(points, missing skills it covers, goals it suits strongly). No points means: don't suggest it."""
    covers = [skill for skill in gaps if teaches(session, skill)]
    taught = session["label"]["skills"]
    nothing_new = bool(taught) and not covers and all(mentioned_in(about, skill) for skill in taught)
    fits = {goal: session["label"]["goals"].get(goal, 0) for goal in goals}
    if nothing_new and "learn" in fits:
        fits["learn"] = 0  # the student already knows everything this session teaches
    strong = [goal for goal in goals if fits[goal] == STRONG]
    if not covers and not strong:
        return 0, [], []
    per_gap = 20 if "learn" in goals else 10
    return 10 * sum(fits.values()) + per_gap * min(len(covers), 3), covers, strong


def choose_talks(sessions, goals, gaps, about, fair_start, fair_end):
    """Up to 3 talks that don't overlap, best first. After the first, talks take at most half of the fair.

    A talk is left out if there would be no time for lunch, or if too many talks would follow each other without a rest.
    """
    fair_minutes = to_minutes(fair_end) - to_minutes(fair_start)
    chosen, left, gaps = [], list(sessions), list(gaps)
    while left and len(chosen) < MAX_TALKS:
        rated = []
        for session in left:
            points, covers, strong = _talk_points(session, goals, gaps, about)
            minutes = sum(minutes_of(s) for s in [*chosen, session])
            overlaps = any(session["start"] < other["end"] and other["start"] < session["end"] for other in chosen)
            if (points and not overlaps and (not chosen or minutes <= fair_minutes / 2)
                    and leaves_time_to_rest([*chosen, session], fair_start, fair_end)):
                rated.append((-points, -len(covers), session["start"], session["title"].lower(), session["id"],
                              {**session, "covers": covers, "strong": strong}))
        if not rated:
            break
        best = min(rated, key=lambda row: row[:5])[5]
        chosen.append(best)
        left = [session for session in left if session["id"] != best["id"]]
        gaps = [skill for skill in gaps if skill not in best["covers"]]  # one talk per missing skill is enough
    return sorted(chosen, key=lambda s: (s["start"], s["id"]))


def leaves_time_to_rest(talks, fair_start, fair_end):
    if needs_lunch(fair_start, fair_end) and find_lunch(talks, fair_start, fair_end, LUNCH_LENGTHS[:2]) is None:
        return False
    row_start = row_end = None
    for start, end in _busy(talks):
        if row_end is not None and start - row_end < BREAK_MINUTES:
            row_end = end
            if row_end - row_start > MAX_TALKS_IN_A_ROW:
                return False
        else:
            row_start, row_end = start, end
    return True


# ---- Timetable ---------------------------------------------------------------------------------------

def to_minutes(text):
    """'09:25' -> 565"""
    return int(text[:2]) * 60 + int(text[3:5])


def _to_text(minutes):
    return f"{minutes // 60:02}:{minutes % 60:02}"


def minutes_of(session):
    return to_minutes(session["end"]) - to_minutes(session["start"])


def _busy(talks):
    return sorted((to_minutes(talk["start"]), to_minutes(talk["end"])) for talk in talks)


def needs_lunch(fair_start, fair_end):
    return to_minutes(fair_start) < LUNCH_IF_OPEN[0] and to_minutes(fair_end) >= LUNCH_IF_OPEN[1]


def find_lunch(talks, fair_start, fair_end, lengths=LUNCH_LENGTHS):
    """(start, end) of the longest possible lunch, as close to 12:30 as the talks allow, or None."""
    busy = _busy(talks)
    first, last = max(LUNCH_FROM, to_minutes(fair_start)), min(LUNCH_UNTIL, to_minutes(fair_end))
    for length in lengths:
        free = [start for start in range(first, last - length + 1, 5)
                if all(start + length <= talk_start or start >= talk_end for talk_start, talk_end in busy)]
        if free:
            start = min(free, key=lambda minute: (abs(minute - LUNCH_IDEAL), minute))
            return start, start + length
    return None


def build_schedule(fair_start, fair_end, booths, talks):
    """REQ_F119: (timetable rows, ids of the booths that fit).

    Talks and lunch are fixed. Booths fill the time between them in the order given (highest score first), with a short
    break before the student has been busy for too long. Every other gap in the day is shown as a break or free time.
    """
    fixed = [{"start": to_minutes(t["start"]), "end": to_minutes(t["end"]), "kind": "session", "title": t["title"],
              "detail": t["location"]} for t in talks]
    lunch = find_lunch(talks, fair_start, fair_end) if needs_lunch(fair_start, fair_end) else None
    if lunch:
        fixed.append({"start": lunch[0], "end": lunch[1], "kind": "lunch", "title": "Lunch break",
                      "detail": "Time to eat, rest or pray"})
    fixed.sort(key=lambda item: item["start"])

    rows, visited, waiting = [], [], list(fixed)
    now, closing = to_minutes(fair_start), to_minutes(fair_end)
    busy_since = now  # when the student last started after a rest
    for booth in booths[:MAX_BOOTHS]:
        while True:
            start = now
            if rows and rows[-1]["kind"] == "booth":
                start += WALK_MINUTES
            if start + VISIT_MINUTES - busy_since > MAX_BUSY_MINUTES:
                start = now + BREAK_MINUTES
            since = start if start - now >= BREAK_MINUTES else busy_since
            coming = waiting[0] if waiting else None
            if coming is None or start + VISIT_MINUTES <= _last_moment(waiting, since):
                break
            # The visit doesn't fit before the next talk or lunch: go there first
            waiting.pop(0)
            if coming["kind"] == "lunch":
                busy_since = coming["end"]
            elif coming["start"] - now >= BREAK_MINUTES:
                busy_since = coming["start"]
            rows.append(coming)
            now = coming["end"]
        if start + VISIT_MINUTES > closing:
            break
        rows.append({"start": start, "end": start + VISIT_MINUTES, "kind": "booth", "title": f"Visit {booth['company']}",
                     "detail": f"Booth {booth['booth_number']}"})
        visited.append(booth["id"])
        busy_since, now = since, start + VISIT_MINUTES
    rows = _with_rest([*rows, *waiting])
    return [{**row, "start": _to_text(row["start"]), "end": _to_text(row["end"])} for row in rows], visited


def _last_moment(waiting, busy_since):
    """When a visit before the next talk or lunch must end.

    That is 15 minutes earlier if the talk, with any talks straight after it, would make it too long without a rest.
    """
    coming = waiting[0]
    busy_until = None
    for item in waiting:
        if item["kind"] != "session" or (busy_until is not None and item["start"] - busy_until >= BREAK_MINUTES):
            break
        busy_until = item["end"]
    too_long = busy_until is not None and busy_until - busy_since > MAX_BUSY_MINUTES
    return coming["start"] - (BREAK_MINUTES if too_long else 0)


def _with_rest(rows):
    """Show the gaps of 15 minutes or more between two rows, except beside lunch, which is already a rest."""
    result = []
    for row in rows:
        gap = row["start"] - result[-1]["end"] if result else 0
        if gap >= FREE_TIME_FROM:
            result.append({"start": result[-1]["end"], "end": row["start"], "kind": "free", "title": "Free time",
                           "detail": "Rest, or visit another booth"})
        elif gap >= BREAK_MINUTES and "lunch" not in (row["kind"], result[-1]["kind"]):
            result.append({"start": result[-1]["end"], "end": row["start"], "kind": "break", "title": "Short break",
                           "detail": ""})
        result.append(row)
    return result
