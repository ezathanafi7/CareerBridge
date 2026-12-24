"""F16 Generate Verified Resume: rewrite, flag anything new, compare, edit, re-score, download."""
import re

from django.db import transaction

from apps.core.pdf import is_resume_heading, tidy_headings
from apps.core.skills import clean_skills_text, mentioned_in, without_typos

from ..models import AIFeature, FlagStatus, VerifiedResume
from ..schemas import ENTITY_KINDS
from .providers import AIUnavailable, call_ai
from .resume_analysis import job_payload


def profile_payload(profile):
    education = " - ".join(part for part in (profile.get_education_level_display() if profile.education_level else "",
                                             profile.get_field_of_study_display() if profile.field_of_study else "",
                                             profile.institution) if part)
    return {"full_name": profile.full_name, "email": profile.user.email, "phone": profile.phone,
            "location": profile.location, "linkedin_url": profile.linkedin_url, "skills": without_typos(profile.skills),
            "experience_summary": profile.experience_summary, "education": education}


def allowed_source(original_text, profile_data):
    """Everything the improved resume may draw on: the original resume and the profile (REQ_F098)."""
    return "\n".join([original_text, *[str(value) for value in profile_data.values()]])


def _words(text):
    """Only the words, so a dash or bracket lost when a PDF is read makes no difference (C# and C++ are kept)."""
    words = re.sub(r"[^\w+#]+", " ", text.lower()).split()
    return " " + " ".join(words) + " "


def _stems(text):
    """The first five letters of every word, so "Developing" and "Developed" count as the same word."""
    return {word[:5] for word in _words(text).split()}


def in_source(source, term):
    """True if the original resume or the profile has this item, ignoring punctuation."""
    return mentioned_in(source, term) or (_words(term).strip() != "" and _words(term) in _words(source))


def find_unsupported(content, entities, source, job_skills_text, existing=()):
    """REQ_F099: items in the new content that do not appear in the original resume or the profile.

    Checks every skill, job title, employer, qualification and certification the AI said it used, plus
    every required skill of the vacancy (the most likely thing to be added). `existing` keeps earlier decisions.
    """
    candidates = [(term, ENTITY_KINDS[kind]) for kind, terms in entities.items() for term in terms]
    candidates += [(skill, "skill") for skill in clean_skills_text(without_typos(job_skills_text))]
    known = {item["text"].lower() for item in existing}
    flags, next_id = list(existing), max((item["id"] for item in existing), default=0) + 1
    for term, kind in candidates:
        if term.lower() in known or not mentioned_in(content, term) or in_source(source, term):
            continue
        known.add(term.lower())
        flags.append({"id": next_id, "text": term, "kind": kind, "status": FlagStatus.PENDING})
        next_id += 1
    return flags


def group_repeated_places(content):
    """In the activities section, write a school once when several short entries in a row have it under them.

    'Cross country / SMK A / Chess / SMK A' -> 'SMK A / - Cross country / - Chess'
    """
    lines = [line.strip() for line in content.splitlines()]
    out, i, section = [], 0, ""

    def pair_at(start):
        """(title, place, next position) if a title and a place are the next two lines of text."""
        found = []
        while start < len(lines) and len(found) < 2:
            if lines[start]:
                if lines[start].startswith("- ") or is_resume_heading(lines[start]):
                    return None
                found.append(lines[start])
            start += 1
        return (*found, start) if len(found) == 2 else None

    while i < len(lines):
        if is_resume_heading(lines[i]):
            section = lines[i]
        is_activity = any(word in section for word in ("ACTIVIT", "CURRICULAR", "INVOLVEMENT", "VOLUNTEER"))
        pair, titles = pair_at(i) if is_activity and lines[i] else None, []
        place, end = (pair[1], i) if pair else ("", i)
        while pair and pair[1].lower() == place.lower() and pair[0].lower() != place.lower():
            titles.append(re.sub(r"\s*\|\s*(.+)$", r" (\1)", pair[0]))
            end = pair[2]
            pair = pair_at(end)
        if len(titles) > 1:
            out += [place, *[f"- {title}" for title in titles]]
            if end < len(lines) and lines[end].startswith("- "):  # its own bullets follow: leave as it was
                out = out[:-len(titles) - 1] + lines[i:end]
            i = end
        else:
            out.append(lines[i])
            i += 1
    return "\n".join(out)


def find_lost_lines(original, content):
    """Lines of the original resume that are mostly not in the new one.

    A line counts as kept when more than half of its words are found close together (within three lines). Looking at
    the whole resume is not enough: "Responsive Web Design" would count as kept because "web" and "design" are used
    in other places. Words are compared by their first five letters, so "Developing" -> "Developed" is not reported.
    """
    def stems(text):
        return {word for word in _stems(text) if len(word) > 2 and not word.isdigit()}

    new = [line for line in content.splitlines() if line.strip()]
    windows = [stems(" ".join(new[i:i + 3])) for i in range(len(new))]
    lost = []
    for line in original.splitlines():
        words = stems(line)
        if re.search(r"available (up)?on request", line, re.IGNORECASE):  # says nothing, so it is not missed
            continue
        if words and not is_resume_heading(line.strip().upper()):
            if max((len(words & window) for window in windows), default=0) <= len(words) / 2:
                lost.append(line.strip())
    return lost


def restore_lost_lines(result, original):
    """If the rewrite left something out, ask once more for it. Keeps the better of the two versions."""
    lost = find_lost_lines(original, result["content"])
    if not lost:
        return result
    try:
        second, _ = call_ai(AIFeature.GENERATION, "restore", result["content"], lost, original)
    except AIUnavailable:
        return result  # the first version is still usable; the page lists what is missing
    if len(find_lost_lines(original, second["content"])) >= len(lost):
        return result
    entities = {kind: result["entities"][kind] + second["entities"][kind] for kind in ENTITY_KINDS}
    return {"content": second["content"], "entities": entities}


@transaction.atomic
def generate_verified_resume(analysis, profile):
    """Ask the AI for an ATS-friendly rewrite and save it as a new version linked to the original."""
    job = analysis.job
    profile_data = profile_payload(profile)
    result, provider = call_ai(AIFeature.GENERATION, "rewrite", analysis.resume_text, profile_data,
                               job_payload(job), analysis.missing_keywords)
    result = restore_lost_lines(result, analysis.resume_text)
    content = group_repeated_places(tidy_headings(result["content"]))
    flags = find_unsupported(content, result["entities"],
                             allowed_source(analysis.resume_text, profile_data), job.skills_required)
    version = VerifiedResume.objects.filter(job_seeker=profile, original_resume=analysis.resume).count() + 1
    return VerifiedResume.objects.create(
        job_seeker=profile, original_resume=analysis.resume, analysis=analysis, version=version,
        original_text=analysis.resume_text, content=content, flagged_items=flags, provider=provider,
    )


def compare_lines(original, improved):
    """REQ_F100: before-and-after rows marked same / added / removed / reworded.

    The rows follow the improved resume. Lines are matched by their words and not by their position, because a resume
    with two columns is read in a different order. Several short original lines can belong to one improved line.
    """
    old = [line.strip() for line in original.splitlines() if _words(line).strip()]
    new = [line.strip() for line in improved.splitlines() if _words(line).strip()]
    sources = [[] for _ in new]  # for each improved line: the positions of the original lines it comes from
    left = []
    for i, line in enumerate(old):  # lines that did not change
        match = next((j for j, text in enumerate(new) if text == line and not sources[j]), None)
        if match is None:
            left.append(i)
        else:
            sources[match].append(i)
    new_words = [_stems(line) for line in new]
    removed = []
    for i in left:  # lines that were reworded, joined or moved
        words = _stems(old[i])
        shared = [len(words & other) for other in new_words]
        # the most shared words first; if equal, the improved line with the fewest other words
        best = max(range(len(new)), key=lambda j: (shared[j], -len(new_words[j])), default=None)
        if best is not None and words and shared[best] >= len(words) / 2:
            sources[best].append(i)
        else:
            removed.append(i)
    rows = []
    for j, line in enumerate(new):
        before = "\n".join(old[i] for i in sorted(sources[j]))
        rows.append({"kind": "same" if before == line else "reworded" if before else "added", "old": before, "new": line})
    return rows + [{"kind": "removed", "old": old[i], "new": ""} for i in removed]


# What is left of a line when its only real content was removed: dates, brackets and separators
LEFTOVER_RE = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\b|\bpresent\b|\bexpected\b"
                         r"|[\d\W_]", re.IGNORECASE)


def _remove_term(content, term):
    """Delete a flagged term from the text and tidy what is left ('Python, Kubernetes, SQL' -> 'Python, SQL')."""
    pattern = re.compile(rf"(?<![\w+#.]){re.escape(term)}(?![\w+#])", re.IGNORECASE)
    lines = []
    for line in content.splitlines():
        if not pattern.search(line):
            lines.append(line)
            continue
        line = pattern.sub("", line)
        line = re.sub(r"\s*,\s*(,\s*)+", ", ", line)        # ", ," -> ", "
        line = re.sub(r"(^[\s,;:]+|[\s,;]+$)", "", line)     # leading/trailing commas
        line = re.sub(r"\s{2,}", " ", line).replace("- ,", "-").strip()
        if LEFTOVER_RE.sub("", line):  # drop lines such as "(2024)" that have nothing left to say
            lines.append(line)
    return "\n".join(lines)


def resolve_flag(verified, flag_id, action):
    """REQ_F101: 'remove' deletes the item from the resume, 'confirm' keeps it as true."""
    for item in verified.flagged_items:
        if item["id"] == flag_id and item["status"] == FlagStatus.PENDING:
            if action == "remove":
                verified.content = _remove_term(verified.content, item["text"])
                item["status"] = FlagStatus.REMOVED
                verified.new_score = None
            elif action == "confirm":
                item["status"] = FlagStatus.CONFIRMED
            verified.save()
            return True
    return False


def update_content(verified, new_content, profile):
    """REQ_F102: save the job seeker's edits. Flags no longer in the text count as removed, and any new
    vacancy skill typed in that is not in the original is flagged too.
    A removed item typed back in needs a decision again. The old score no longer applies."""
    new_content = tidy_headings(new_content)
    flags = []
    for item in verified.flagged_items:
        in_text = mentioned_in(new_content, item["text"])
        if item["status"] == FlagStatus.PENDING and not in_text:
            item = {**item, "status": FlagStatus.REMOVED}
        elif item["status"] == FlagStatus.REMOVED and in_text:  # typed back in: needs a decision again
            item = {**item, "status": FlagStatus.PENDING}
        flags.append(item)
    job_skills = verified.analysis.job.skills_required if verified.analysis.job else ""
    source = allowed_source(verified.original_text, profile_payload(profile))
    verified.flagged_items = find_unsupported(new_content, {}, source, job_skills, existing=flags)
    verified.content = new_content
    verified.new_score = None
    verified.save()


def rescore(verified):
    """REQ_F103: score the improved resume against the same vacancy."""
    result, _ = call_ai(AIFeature.GENERATION, "analyse", verified.content, job_payload(verified.analysis.job))
    verified.new_score = result["overall_score"]
    verified.save(update_fields=["new_score", "updated_at"])
    return result
