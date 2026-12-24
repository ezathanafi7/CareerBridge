"""Offline provider: simple, rule-based results so the system can be demonstrated and tested without an API key.

Selected with AI_PROVIDER=offline. It follows the same rubric and returns the same JSON shapes as Gemini,
but it only does keyword matching (no semantic matching), and every page says which provider was used.
"""
import re

from apps.core.skills import clean_skills_text, mentioned_in

from .. import schemas

HEADINGS = {
    "summary": ("summary", "profile", "objective", "about me", "career objective", "professional summary"),
    "skills": ("skills", "technical skills", "key skills", "core skills", "skills and tools"),
    "experience": ("experience", "work experience", "employment", "work history", "internship", "internships",
                   "professional experience"),
    "projects": ("projects", "academic projects", "personal projects"),
    "education": ("education", "academic background", "qualifications", "education background"),
    "certifications": ("certifications", "certificates", "certification", "licences", "licenses"),
}
CORE_SECTIONS = ("summary", "skills", "experience", "education")
BULLETS = ("- ", "• ", "* ", "● ", "▪ ")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PHONE_RE = re.compile(r"(\+?6?0)?1\d[-\s]?\d{3,4}[-\s]?\d{4}|\+?\d[\d\s-]{8,}\d")


def heading_of(line):
    """'Work Experience:' -> 'experience'; None if the line is not a heading."""
    cleaned = line.strip().strip(":").strip().lower()
    if len(cleaned.split()) > 4:
        return None
    for section, names in HEADINGS.items():
        if cleaned in names:
            return section
    return None


def split_sections(text):
    """{'header': [...lines before the first heading], 'experience': [...], ...} in the order found."""
    sections, current = {"header": []}, "header"
    for line in (text or "").splitlines():
        if not line.strip():
            continue
        section = heading_of(line)
        if section:
            current = section
            sections.setdefault(current, [])
        else:
            sections[current].append(line.strip())
    return sections


def _skill_match(required_text, candidate_text):
    required = clean_skills_text(required_text)
    matched = [skill for skill in required if mentioned_in(candidate_text, skill)]
    missing = [skill for skill in required if skill not in matched]
    return required, matched, missing


class OfflineProvider:
    name = "offline"

    # ---- F15 -------------------------------------------------------------------------------------
    def analyse(self, resume_text, job):
        required, matched, missing = _skill_match(job["skills"], resume_text)
        sections = split_sections(resume_text)
        lines = [line for lines in sections.values() for line in lines]

        found = [name for name in CORE_SECTIONS if name in sections]
        structure = round(len(found) / len(CORE_SECTIONS) * 100)
        keywords = round(len(matched) / len(required) * 100) if required else 50
        bullets = sum(1 for line in lines if line.startswith(BULLETS))
        numbers = sum(1 for line in lines if re.search(r"\d", line) and not EMAIL_RE.search(line))
        clarity = min(100, 30 + 10 * min(bullets, 4) + 10 * min(numbers, 3))
        checks = {
            "an email address": bool(EMAIL_RE.search(resume_text)),
            "a phone number": bool(PHONE_RE.search(resume_text)),
            "an education section": "education" in sections,
            "experience or projects": "experience" in sections or "projects" in sections,
            "a skills section": "skills" in sections,
        }
        completeness = round(sum(checks.values()) / len(checks) * 100)
        absent = [name for name, ok in checks.items() if not ok]
        missing_headings = [name.title() for name in CORE_SECTIONS if name not in sections]

        recommendations = []
        if missing:
            recommendations.append(f"If you have experience with {', '.join(missing[:5])}, mention it clearly, "
                                   f"for example in your Skills section or in a project bullet point.")
        if missing_headings:
            recommendations.append(f"Add the standard heading(s) {', '.join(missing_headings)} so an ATS can "
                                   f"find each part of your resume.")
        if bullets < 3:
            recommendations.append("Describe your experience and projects as short bullet points that start "
                                   "with an action verb, such as 'Built', 'Led' or 'Improved'.")
        if numbers < 2:
            recommendations.append("Add numbers that show results, for example '- Reduced report time by 30%'.")
        if absent:
            recommendations.append(f"Make sure your resume includes {', '.join(absent)}.")
        if not recommendations:
            recommendations.append("Your resume covers the basics well. Tailor your summary to this vacancy.")

        return schemas.clean_analysis({
            "breakdown": {
                "structure": {"score": structure, "explanation":
                              f"Found {len(found)} of 4 standard headings"
                              + (f"; missing: {', '.join(missing_headings)}." if missing_headings else ".")},
                "keywords": {"score": keywords, "explanation":
                             f"{len(matched)} of {len(required)} required skills appear in your resume."},
                "clarity": {"score": clarity, "explanation":
                            f"{bullets} bullet point(s) and {numbers} line(s) with numbers or results."},
                "completeness": {"score": completeness, "explanation":
                                 "All key details are present." if not absent else
                                 f"Missing: {', '.join(absent)}."},
            },
            "matched_keywords": matched, "missing_keywords": missing, "recommendations": recommendations,
        })

    # ---- F16 -------------------------------------------------------------------------------------
    def rewrite(self, resume_text, profile, job, missing_keywords):
        """Re-arrange the original into the ATS template. Adds nothing that is not in the resume or profile."""
        sections = split_sections(resume_text)
        out = []

        contact = [profile["full_name"]] + [profile[key] for key in ("email", "phone", "location", "linkedin_url")
                                            if profile.get(key)]
        out += ["CONTACT", *contact, ""]

        # Lines before the first heading that are not the name or contact details are kept in the summary,
        # so a resume without headings loses nothing.
        intro = [line for line in sections["header"] if not EMAIL_RE.search(line) and not PHONE_RE.search(line)
                 and line.lower() != profile["full_name"].lower()]
        summary = sections.get("summary", []) + intro
        if not summary and profile.get("experience_summary"):
            summary = [profile["experience_summary"]]
        if summary:
            out += ["SUMMARY", " ".join(summary), ""]

        skills = clean_skills_text(", ".join([profile.get("skills", ""), *sections.get("skills", [])]
                                             ).replace("•", ",").replace(" - ", ","))
        if skills:
            out += ["SKILLS", ", ".join(skills), ""]

        for name in ("experience", "projects", "education", "certifications"):
            lines = sections.get(name, [])
            if name == "education" and not lines and profile.get("education"):
                lines = [profile["education"]]
            if lines:
                out.append(name.upper())
                for line in lines:
                    for bullet in BULLETS:
                        if line.startswith(bullet):
                            line = "- " + line[len(bullet):]
                            break
                    out.append(line)
                out.append("")

        return schemas.clean_rewrite({"content": "\n".join(out).strip(), "entities": {"skills": skills}})

    def restore(self, content, lost_lines, resume_text):
        """Add the lines that were left out at the end, under their own heading."""
        extra = "\n".join(line if line.startswith("- ") else f"- {line}" for line in lost_lines)
        return schemas.clean_rewrite({"content": f"{content}\n\nADDITIONAL INFORMATION\n{extra}", "entities": {}})

    # ---- F17 -------------------------------------------------------------------------------------
    def rank_jobs(self, candidate, jobs):
        about = f"{candidate['skills']}\n{candidate['resume_text']}"
        results = []
        for job in jobs:
            required, matched, missing = _skill_match(job["skills"], about)
            same_field = job["field_of_study"] == candidate["field_of_study"]
            skill_part = len(matched) / len(required) if required else 0
            score = round(75 * skill_part + (25 if same_field else 0))
            reason = (f"You have {', '.join(matched[:4])}" if matched else "Few of the required skills match")
            reason += f"; missing {', '.join(missing[:3])}." if missing else "; all required skills match."
            if same_field:
                reason += " Same field of study."
            results.append({"job_id": job["id"], "score": score, "reason": reason})
        return schemas.clean_ranking({"results": results}, {job["id"] for job in jobs})

    # ---- F18 -------------------------------------------------------------------------------------
    def fair_plan(self, candidate, goals, employers, sessions):
        about = f"{candidate['skills']}\n{candidate['resume_text']}"
        employer_results, all_gaps = [], []
        for employer in employers:
            skills_text = ", ".join([employer["required_skills"], *[v["skills"] for v in employer["vacancies"]]])
            required, matched, missing = _skill_match(skills_text, about)
            score = round(len(matched) / len(required) * 80) if required else 40
            if "job" in goals and employer["booth_purpose"] in ("hiring", "internships", "graduate_programme"):
                score += 10
            if "explore" in goals and employer["booth_purpose"] == "showcase":
                score += 15
            if "network" in goals:
                score += 5
            if employer["field_of_study"] and employer["field_of_study"] == candidate["field_of_study"]:
                score += 10
            all_gaps += missing
            reason = (f"Your {', '.join(matched[:3])} match what they look for." if matched
                      else "Few direct skill matches, but worth a visit for your goals.")
            employer_results.append({"id": employer["id"], "score": score, "highlight_skills": matched[:6],
                                     "skill_gaps": missing[:6], "reason": reason})

        goal_types = {"learn": {"workshop", "resume_clinic"}, "explore": {"talk", "panel"}, "network": {"panel"},
                      "job": {"resume_clinic"}}
        wanted_types = set().union(*(goal_types.get(goal, set()) for goal in goals)) if goals else set()
        session_results = []
        for session in sessions:
            covers = [gap for gap in dict.fromkeys(all_gaps) if mentioned_in(session["topics"], gap)]
            if covers:
                session_results.append({"id": session["id"], "reason": f"Covers your skill gap(s): {', '.join(covers[:3])}."})
            elif session["type"] in wanted_types:
                session_results.append({"id": session["id"], "reason": "Fits your goals for this fair."})

        return schemas.clean_fair_plan(
            {"employers": employer_results, "sessions": session_results,
             "summary": "Start with the booths that match you best and attend the sessions that cover your "
                        "skill gaps. Bring copies of your resume and prepare a short introduction."},
            {e["id"] for e in employers}, {s["id"] for s in sessions})
