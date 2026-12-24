"""Helpers for skills stored as comma-separated text, e.g. "Python, Django, SQL"."""
import re
from functools import lru_cache

from .skill_list import KNOWN_SKILLS, NOT_JOB_SKILLS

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
    "c plus plus": "c++",
    "html5": "html",
    "css3": "css",
    "vue": "vue.js",
    "vuejs": "vue.js",
    "nextjs": "next.js",
    "restful api": "rest api",
    "rest apis": "rest api",
    "ms excel": "microsoft excel",
    "ms word": "microsoft word",
    "powerbi": "power bi",
}

OFFICIAL_NAMES = {name.lower(): name for name in KNOWN_SKILLS}  # "postgresql" -> "PostgreSQL"

MAX_SKILLS = 30
MAX_SKILL_LENGTH = 40


def _tidy(part):
    """'  Machine   Learning ' -> 'Machine Learning'."""
    return re.sub(r"\s+", " ", part).strip()


def _plain_key(name):
    lowered = name.lower()
    return ALIASES.get(lowered, lowered)


def _slips(a, b, limit):
    """How many typing slips turn a into b: a letter missing, extra or wrong, or two letters swapped.

    _slips("dajngo", "django", 2) -> 1.  Anything over the limit is returned as limit + 1.
    """
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    before_last, last = [], list(range(len(b) + 1))
    for i, letter in enumerate(a, start=1):
        row = [i]
        for j, other in enumerate(b, start=1):
            cost = min(last[j] + 1, row[j - 1] + 1, last[j - 1] + (letter != other))
            if i > 1 and j > 1 and letter == b[j - 2] and a[i - 2] == other:
                cost = min(cost, before_last[j - 2] + 1)
            row.append(cost)
        if min(row) > limit:
            return limit + 1
        before_last, last = last, row
    return last[-1]


@lru_cache(maxsize=4096)
def closest_skill(name, limit=None):
    """The known skill this looks like a typing mistake of, or None. closest_skill("dajngo") -> "Django"

    Names in the list are never changed, so Preact is not taken for React. Without a limit, short words may have one
    slip and longer ones two.
    """
    word = _tidy(name).lower()
    if len(word) < 4 or word in OFFICIAL_NAMES or word in ALIASES or word.rstrip("s") in OFFICIAL_NAMES:
        return None
    limit = limit or (2 if len(word) >= 8 else 1)
    best, best_slips = None, limit + 1
    for known, official in OFFICIAL_NAMES.items():
        # "ISO 9001" is not a slip of "ISO 9002", and very short names are too easy to hit by accident
        if len(known) < 4 or re.sub(r"\D", "", known) != re.sub(r"\D", "", word):
            continue
        slips = _slips(word, known, limit)
        if slips < best_slips:
            best, best_slips = official, slips
        elif slips == best_slips and slips <= limit:
            best = None  # two skills are equally close: don't guess
    return best


def _sure_match(name):
    """A typo clear enough to use without asking: one slip in a word of five letters or more."""
    return closest_skill(name, limit=1) if len(_tidy(name)) >= 5 else None


def _key(name):
    """The name used for comparing, so "dajngo", "Django" and "django" are the same skill."""
    return _plain_key(_sure_match(name) or name)


def skill_key(name):
    """For comparing two skills: skill_key("JS") == skill_key("JavaScript")."""
    return _key(_tidy(name))


def parse_skills(text):
    """'Python, dajngo , JS' -> {'python', 'django', 'javascript'} (for comparing)."""
    return {_key(_tidy(part)) for part in (text or "").split(",") if _tidy(part)}


def clean_skills_text(text):
    """Tidy what the user typed, keeping their order and capitals and removing duplicates.

    'Python,  django , python,JS' -> ['Python', 'django', 'JS']
    """
    seen, result = set(), []
    for part in re.split(r"[,\n]", text or ""):  # a new line also separates two skills
        name = _tidy(part)
        if name and _plain_key(name) not in seen:
            seen.add(_plain_key(name))
            result.append(name)
    return result


def without_typos(text):
    """The same skills with clear typos corrected, for comparing with other text and for the AI prompts.

    What the user typed is never changed in the database. 'dajngo, MyOwnTool' -> 'Django, MyOwnTool'
    """
    return ", ".join(_sure_match(name) or name for name in clean_skills_text(text))


def spelling_suggestions(text, capitals=False):
    """Skills that look misspelled, and what they probably mean: [{"from": "dajngo", "to": ["Django"], ...}].

    With capitals=True, also skills whose capital letters differ from the official name (postgresql -> PostgreSQL).
    """
    suggestions = []
    for name in clean_skills_text(text):
        meant = closest_skill(name)
        if meant:
            suggestions.append({"from": name, "to": [meant], "reason": "Spelling"})
        elif capitals and OFFICIAL_NAMES.get(name.lower(), name) != name:
            suggestions.append({"from": name, "to": [OFFICIAL_NAMES[name.lower()]], "reason": "Capital letters"})
    return suggestions


def official_name(name):
    """'rest api' -> 'REST API', 'ReactJS' -> 'React'. A skill that isn't in our list stays as it is."""
    tidy = _tidy(name)
    return OFFICIAL_NAMES.get(tidy.lower()) or OFFICIAL_NAMES.get(_plain_key(tidy), tidy)


def job_skills_in(text, any_case=False):
    """The known skills written in a text, in the order they appear, without soft skills and spoken languages.

    Capital letters must match unless any_case=True, so "go" and "excel" in a sentence are not taken for Go and Excel.
    """
    text, found = text or "", []
    names = {name: name for name in KNOWN_SKILLS} | {alias: OFFICIAL_NAMES[target] for alias, target in ALIASES.items()
                                                     if target in OFFICIAL_NAMES and any_case}
    for written in sorted(names, key=len, reverse=True):  # "Spring Boot" is found before "Spring"
        if names[written].lower() in NOT_JOB_SKILLS:
            continue
        pattern = re.compile(rf"(?<![\w+#.]){re.escape(written)}(?![\w+#])", re.IGNORECASE if any_case else 0)
        match = pattern.search(text)
        if match:
            found.append((match.start(), names[written]))
            text = pattern.sub(lambda m: " " * len(m.group()), text)  # so that "Spring" isn't found inside it again
    return list(dict.fromkeys(name for _, name in sorted(found)))


def add_skills(current, new, max_length=500):
    """Add new skills after the ones already in the box: (text, [the skills that were added]).

    'python' + ['Python', 'Django'] -> ('Python, Django', ['Django'])
    """
    skills = [official_name(name) if name.lower() in OFFICIAL_NAMES else name for name in clean_skills_text(current)]
    have, added = {_key(name) for name in skills}, []
    for name in new:
        fits = len(skills) < MAX_SKILLS and len(", ".join([*skills, name])) <= max_length
        if _key(name) not in have and fits:
            have.add(_key(name))
            skills.append(name)
            added.append(name)
    return ", ".join(skills), added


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
    names = {wanted, _tidy(skill).lower()} | {alias for alias, target in ALIASES.items() if target == wanted}
    lowered = (text or "").lower()
    return any(re.search(rf"(?<![\w+#.]){re.escape(name)}(?![\w+#])", lowered) for name in names)
