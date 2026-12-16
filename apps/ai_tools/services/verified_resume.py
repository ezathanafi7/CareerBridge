"""F16 Generate Verified Resume: rewrite, flag anything new, compare, edit, re-score, download."""
import difflib
import re

from django.db import transaction

from apps.core.skills import clean_skills_text, mentioned_in

from ..models import AIFeature, FlagStatus, VerifiedResume
from ..schemas import ENTITY_KINDS
from .providers import call_ai
from .resume_analysis import job_payload


def profile_payload(profile):
    education = " - ".join(part for part in (profile.get_education_level_display() if profile.education_level else "",
                                             profile.get_field_of_study_display() if profile.field_of_study else "",
                                             profile.institution) if part)
    return {"full_name": profile.full_name, "email": profile.user.email, "phone": profile.phone,
            "location": profile.location, "linkedin_url": profile.linkedin_url, "skills": profile.skills,
            "experience_summary": profile.experience_summary, "education": education}


def allowed_source(original_text, profile_data):
    """Everything the improved resume may draw on: the original resume and the profile (REQ_F098)."""
    return "\n".join([original_text, *[str(value) for value in profile_data.values()]])


def find_unsupported(content, entities, source, job_skills_text, existing=()):
    """REQ_F099: items in the new content that do not appear in the original resume or the profile.

    Checks every skill, job title, employer, qualification and certification the AI said it used, plus
    every required skill of the vacancy (the most likely thing to be added). `existing` keeps earlier decisions.
    """
    candidates = [(term, ENTITY_KINDS[kind]) for kind, terms in entities.items() for term in terms]
    candidates += [(skill, "skill") for skill in clean_skills_text(job_skills_text)]
    known = {item["text"].lower() for item in existing}
    flags, next_id = list(existing), max((item["id"] for item in existing), default=0) + 1
    for term, kind in candidates:
        if term.lower() in known or not mentioned_in(content, term) or mentioned_in(source, term):
            continue
        known.add(term.lower())
        flags.append({"id": next_id, "text": term, "kind": kind, "status": FlagStatus.PENDING})
        next_id += 1
    return flags


@transaction.atomic
def generate_verified_resume(analysis, profile):
    """Ask the AI for an ATS-friendly rewrite and save it as a new version linked to the original."""
    job = analysis.job
    profile_data = profile_payload(profile)
    result, provider = call_ai(AIFeature.GENERATION, "rewrite", analysis.resume_text, profile_data,
                               job_payload(job), analysis.missing_keywords)
    flags = find_unsupported(result["content"], result["entities"],
                             allowed_source(analysis.resume_text, profile_data), job.skills_required)
    version = VerifiedResume.objects.filter(job_seeker=profile, original_resume=analysis.resume).count() + 1
    return VerifiedResume.objects.create(
        job_seeker=profile, original_resume=analysis.resume, analysis=analysis, version=version,
        original_text=analysis.resume_text, content=result["content"], flagged_items=flags, provider=provider,
    )


def compare_lines(original, improved):
    """REQ_F100: before-and-after rows marked same / added / removed / reworded."""
    old = [line.strip() for line in original.splitlines() if line.strip()]
    new = [line.strip() for line in improved.splitlines() if line.strip()]
    rows = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=old, b=new, autojunk=False).get_opcodes():
        if tag == "equal":
            rows += [{"kind": "same", "old": line, "new": line} for line in old[i1:i2]]
        elif tag == "delete":
            rows += [{"kind": "removed", "old": line, "new": ""} for line in old[i1:i2]]
        elif tag == "insert":
            rows += [{"kind": "added", "old": "", "new": line} for line in new[j1:j2]]
        else:  # replace: pair the lines up as reworded, extras are added or removed
            pairs = max(i2 - i1, j2 - j1)
            for k in range(pairs):
                before = old[i1 + k] if i1 + k < i2 else ""
                after = new[j1 + k] if j1 + k < j2 else ""
                kind = "reworded" if before and after else ("removed" if before else "added")
                rows.append({"kind": kind, "old": before, "new": after})
    return rows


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
        if line and line not in ("-", ":"):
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
