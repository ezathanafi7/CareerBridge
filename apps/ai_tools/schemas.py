"""Check and tidy every AI reply before it is used, whichever provider produced it.

Anything missing or out of range is fixed or rejected here, so templates can trust the data.
"""
from .prompts import RUBRIC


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


def clean_fair_plan(data, employer_ids, session_ids):
    data = _require_dict(data)
    employers, seen = [], set()
    for item in data.get("employers") or []:
        if isinstance(item, dict) and item.get("id") in employer_ids and item["id"] not in seen:
            seen.add(item["id"])
            employers.append({"id": item["id"], "score": _score(item.get("score")),
                              "highlight_skills": _strings(item.get("highlight_skills"), limit=10),
                              "skill_gaps": _strings(item.get("skill_gaps"), limit=10),
                              "reason": str(item.get("reason", "")).strip()[:300]})
    sessions, seen = [], set()
    for item in data.get("sessions") or []:
        if isinstance(item, dict) and item.get("id") in session_ids and item["id"] not in seen:
            seen.add(item["id"])
            sessions.append({"id": item["id"], "reason": str(item.get("reason", "")).strip()[:300]})
    return {"employers": employers, "sessions": sessions, "summary": str(data.get("summary", "")).strip()[:600]}
