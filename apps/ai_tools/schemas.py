"""Check and tidy every AI reply before it is used, whichever provider produced it.

Anything missing or out of range is fixed or rejected here, so templates can trust the data.
"""
from apps.core.skill_list import NOT_JOB_SKILLS
from apps.core.skills import MAX_SKILL_LENGTH, MAX_SKILLS, OFFICIAL_NAMES, clean_skills_text, official_name

from .prompts import RUBRIC
from .services.fair_rules import basic_label


class AIResponseError(Exception):
    """The AI reply did not have the expected shape."""


def _score(value):
    try:
        return max(0, min(100, round(float(value))))
    except (TypeError, ValueError) as error:
        raise AIResponseError(f"Score is not a number: {value!r}") from error


def _strings(values, limit=30, max_length=200):
    if not isinstance(values, list):
        return []
    cleaned, seen = [], set()
    for value in values:
        text = str(value).strip()[:max_length]
        if text and text.lower() not in seen:
            seen.add(text.lower())
            cleaned.append(text)
    return cleaned[:limit]


def _require_dict(data):
    if not isinstance(data, dict):
        raise AIResponseError("The reply is not a JSON object.")
    return data


def overall_score(breakdown):
    """Weighted total of the four criteria (weights in prompts.RUBRIC)."""
    return round(sum(breakdown[name]["score"] * weight for name, (weight, _) in RUBRIC.items()) / 100)


def clean_analysis(data):
    data = _require_dict(data)
    raw = _require_dict(data.get("breakdown"))
    breakdown = {}
    for name in RUBRIC:
        part = _require_dict(raw.get(name))
        breakdown[name] = {"score": _score(part.get("score")), "explanation": str(part.get("explanation", ""))[:600]}
    return {
        "breakdown": breakdown,
        "overall_score": overall_score(breakdown),
        "matched_keywords": _strings(data.get("matched_keywords")),
        "missing_keywords": _strings(data.get("missing_keywords")),
        "recommendations": _strings(data.get("recommendations"), limit=8, max_length=400),
    }


ENTITY_KINDS = {"skills": "skill", "job_titles": "job title", "employers": "employer",
                "qualifications": "qualification", "certifications": "certification"}


def clean_rewrite(data):
    data = _require_dict(data)
    content = str(data.get("content", "")).strip()
    if not content:
        raise AIResponseError("The rewritten resume is empty.")
    entities = data.get("entities") if isinstance(data.get("entities"), dict) else {}
    return {"content": content[:20000],
            "entities": {kind: _strings(entities.get(kind), limit=60) for kind in ENTITY_KINDS}}


def clean_ranking(data, allowed_ids):
    data = _require_dict(data)
    results, seen = [], set()
    for item in data.get("results") or []:
        if not isinstance(item, dict):
            continue
        try:
            job_id = int(item.get("job_id"))
        except (TypeError, ValueError):
            continue
        if job_id in allowed_ids and job_id not in seen:  # ignore ids the AI made up
            seen.add(job_id)
            results.append({"job_id": job_id, "score": _score(item.get("score")),
                            "reason": str(item.get("reason", "")).strip()[:300]})
    return results


def clean_fair_labels(data, items):
    """One label per item, in the same order: {"goals": {"job": 0, ...}, "skills": [...]}.

    An item the AI left out gets the basic label of its type, so that every item is only read once.
    """
    results = _require_dict(data).get("results")
    if not isinstance(results, list):
        raise AIResponseError("The reply has no list of results.")
    answers = {item.get("id"): item for item in results if isinstance(item, dict)}
    if not any(number in answers for number in range(len(items))):
        raise AIResponseError("The reply has no result for any item.")
    labels = []
    for number, item in enumerate(items):
        label = basic_label(item)
        if number in answers:
            answer = answers[number]
            goals = {goal: answer.get(goal) if answer.get(goal) in (0, 1, 2) else 0 for goal in label["goals"]}
            if item["kind"] == "booth":
                goals["network"] = max(goals["network"], 1)  # every booth is a chance to meet somebody
                skills = []
            else:
                skills = clean_skills_text(", ".join(official_name(s) for s in _strings(answer.get("skills"), limit=6)
                                                     if "," not in s and len(s) <= MAX_SKILL_LENGTH))
            label = {"goals": goals, "skills": skills}
        labels.append(label)
    return labels


def clean_fair_advice(data, booth_ids):
    """{"booths": {id: advice}, "summary": "..."} for the booths in the plan only."""
    data = _require_dict(data)
    booths = {item["id"]: str(item.get("advice", "")).strip()[:400] for item in data.get("booths") or []
              if isinstance(item, dict) and item.get("id") in booth_ids}
    if not booths:
        raise AIResponseError("The reply has no advice for the booths.")
    return {"booths": booths, "summary": str(data.get("summary", "")).strip()[:600]}


def clean_skill_check(data, skills):
    """Only the skills that need a change: [{"from": "dajngo", "to": ["Django"], "reason": "Spelling"}].

    An empty "to" means "remove it". Capital letters of common skills come from our own list, not from the AI.
    """
    results = _require_dict(data).get("results")
    if not isinstance(results, list):
        raise AIResponseError("The reply has no list of results.")
    answers = {str(item.get("item", "")).strip().lower(): item for item in results if isinstance(item, dict)}
    suggestions = []
    for skill in skills:
        answer = answers.get(skill.lower(), {})
        status = answer.get("status")
        names = [OFFICIAL_NAMES.get(name.lower(), name) for name in _strings(answer.get("correct"), limit=6)]
        names = [name for name in names if "," not in name and len(name) <= MAX_SKILL_LENGTH]
        if status == "not_skill" and skill.lower() not in OFFICIAL_NAMES:
            suggestions.append({"from": skill, "to": [], "reason": "Not recognised as a skill"})
            continue
        if status == "split" and len(names) > 1 and skill.lower() not in OFFICIAL_NAMES:
            suggestions.append({"from": skill, "to": names, "reason": "Comma missing"})
            continue
        if skill.lower() in OFFICIAL_NAMES:
            name = OFFICIAL_NAMES[skill.lower()]
        else:
            name = names[0] if status == "fix" and names else skill
        if name != skill:
            reason = "Capital letters" if name.lower() == skill.lower() else "Spelling"
            suggestions.append({"from": skill, "to": [name], "reason": reason})
    return suggestions


def clean_skill_import(data, resume_text):
    """The skills found in a resume: ["Python", "Django"].

    Dropped: anything whose "written" words are not really in the resume, soft skills and spoken languages.
    """
    items = _require_dict(data).get("skills")
    if not isinstance(items, list):
        raise AIResponseError("The reply has no list of skills.")
    source, names = " ".join(resume_text.lower().split()), []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = official_name(str(item.get("skill", "")).strip())
        written = " ".join(str(item.get("written", "")).lower().split())
        if (name and written and written in source and "," not in name and len(name) <= MAX_SKILL_LENGTH
                and name.lower() not in NOT_JOB_SKILLS):
            names.append(name)
    return clean_skills_text(", ".join(names))[:MAX_SKILLS]
