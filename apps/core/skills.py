"""Helpers for skills stored as comma-separated text, e.g. "Python, Django, SQL"."""
import re

# Different ways people write the same skill: what they type (lowercase) -> the name we compare.
ALIASES = {
    "js": "javascript",
    "reactjs": "react",
    "react.js": "react",
    "nodejs": "node.js",
    "node": "node.js",
    "postgres": "postgresql",
    "py": "python",
    "ml": "machine learning",
    "c sharp": "c#",
}

MAX_SKILLS = 30
MAX_SKILL_LENGTH = 40


def _tidy(part):
    """'  Machine   Learning ' -> 'Machine Learning'."""
    return re.sub(r"\s+", " ", part).strip()


def _key(name):
    lowered = name.lower()
    return ALIASES.get(lowered, lowered)


def parse_skills(text):
    """'Python, django , JS' -> {'python', 'django', 'javascript'} (for comparing)."""
    return {_key(_tidy(part)) for part in (text or "").split(",") if _tidy(part)}


def clean_skills_text(text):
    """Tidy what the user typed, keeping their order and capitals and removing duplicates.

    'Python,  django , python,JS' -> ['Python', 'django', 'JS']
    """
    seen, result = set(), []
    for part in (text or "").split(","):
        name = _tidy(part)
        if name and _key(name) not in seen:
            seen.add(_key(name))
            result.append(name)
    return result


def skill_overlap(required_text, candidate_text):
    """Compare two skill lists. Returns {"score": 0-100, "matched": [...], "missing": [...]}."""
    required, candidate = parse_skills(required_text), parse_skills(candidate_text)
    if not required:
        return {"score": 0, "matched": [], "missing": []}
    matched = required & candidate
    return {
        "score": round(len(matched) / len(required) * 100),
        "matched": sorted(matched),
        "missing": sorted(required - candidate),
    }


def mentioned_in(text, skill):
    """True if the skill (or one of its aliases) appears in free text as a whole word.

    mentioned_in("Built REST APIs in Django and JS", "JavaScript") -> True
    """
    wanted = _key(_tidy(skill))
    names = {wanted} | {alias for alias, target in ALIASES.items() if target == wanted}
    lowered = (text or "").lower()
    return any(re.search(rf"(?<![\w+#.]){re.escape(name)}(?![\w+#])", lowered) for name in names)
