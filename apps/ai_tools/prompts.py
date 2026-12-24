"""The fixed prompts and scoring rubric sent to the Gemini API (REQ_F089).

Every prompt asks for JSON only; schemas.py checks the reply before anything is saved or shown.
"""
import json

# The four parts of the advisory score and their weights (REQ_F092). They add up to 100.
RUBRIC = {
    "structure": (20, "Standard headings (Summary, Skills, Experience, Education), one column, logical order, "
                      "no tables or graphics."),
    "keywords": (40, "How many of the vacancy's required skills and important terms appear in the resume, "
                     "counting clear synonyms (semantic matches)."),
    "clarity": (20, "Short, specific bullet points that start with action verbs and show results with numbers."),
    "completeness": (20, "Contact details, education, skills and experience or projects are all present."),
}

SYSTEM_RULES = (
    "You are a careful career assistant for university students and graduates in Malaysia. "
    "Reply with JSON only, exactly in the requested shape. Never invent facts about the candidate."
)


def _job_block(job):
    return (f"VACANCY\nTitle: {job['title']}\nRequired skills: {job['skills']}\n"
            f"Description: {job['description']}\nRequirements: {job['requirements']}")


def analysis_prompt(resume_text, job):
    # The weights are left out on purpose: with "(20 points)" here, Gemini answered 20 (out of 20) instead of 100.
    # schemas.overall_score applies them.
    rubric = "\n".join(f"- {name}: {rule}" for name, (_, rule) in RUBRIC.items())
    return f"""{SYSTEM_RULES}

Evaluate how well this resume would pass an applicant tracking system for the vacancy below.
Score each criterion as a percentage from 0 to 100, on its own: 100 means it is fully met, 50 means about half
is met and 0 means nothing is met. The score must agree with your explanation. Use this rubric:
{rubric}

Use keyword AND semantic matching: a skill counts as matched if the resume shows it with the same or an
equivalent term. List the vacancy keywords that are matched and those that are missing.
Give 3 to 6 recommendations in plain, friendly language that a student can act on.

Return JSON:
{{"breakdown": {{"structure": {{"score": 0, "explanation": ""}}, "keywords": {{"score": 0, "explanation": ""}},
  "clarity": {{"score": 0, "explanation": ""}}, "completeness": {{"score": 0, "explanation": ""}}}},
 "matched_keywords": [""], "missing_keywords": [""], "recommendations": [""]}}

{_job_block(job)}

RESUME
{resume_text}"""


def rewrite_prompt(resume_text, profile, job, missing_keywords):
    return f"""{SYSTEM_RULES}

Rewrite the resume so it is easier for an applicant tracking system to read for the vacancy below.

STRICT RULES
1. Use ONLY information found in the ORIGINAL RESUME or the PROFILE. Do not add any skill, job title,
   employer, qualification or certification that is not there, even if the vacancy asks for it.
   Missing keywords from the vacancy may be used only if the original already shows them in other words.
2. KEEP EVERYTHING. Every job, project, qualification, certification, activity and language in the original must
   appear in the new resume, with its dates, numbers, grades, links and full names. Improve the wording of a
   bullet point, but never delete, merge or shorten an entry because it is less relevant to the vacancy.
3. The original was read from a PDF, so dashes and brackets may be missing ("Sep 2023  Jul 2027" means
   "Sep 2023 - Jul 2027"). Put them back. Take the name, phone, email and location from the PROFILE when given.
4. Plain text, single column. Headings in CAPITALS on their own line, in this order where there is content:
   CONTACT, SUMMARY, SKILLS, EXPERIENCE, PROJECTS, EDUCATION, ACTIVITIES, CERTIFICATIONS, LANGUAGES.
   Strengths and soft skills go under SKILLS as "Soft skills: ...". Knowledge goes under SKILLS as bullet points.
   Any other section keeps its own heading after these (for example AWARDS or REFERENCES). Under CONTACT put the name first, then each detail on its own line.
5. Under EXPERIENCE, PROJECTS, EDUCATION and ACTIVITIES write each entry like this, with a blank line between
   entries (leave out the " | " and the date only if the original has no date):
   Job title, project name or qualification | Jun 2025 - Aug 2025
   Employer or institution, place, grade or tools used
   - Bullet point
   When several activities belong to the same school or organisation, write its name ONCE as the entry title and
   list the activities under it as bullet points. Never repeat the same name for each one.
   Do not write names in ALL CAPITALS: use "Politeknik Sultan Mizan", and keep short forms such as SMK or SPM.
6. Under SKILLS keep the original groups, one per line, like "Languages: Python, Java".
   Under CERTIFICATIONS write one per line with the full name, the provider and the year.
7. Bullet points start with "- " and an action verb. No tables, columns, icons or graphics.
8. For applicant tracking systems: write full job titles and company names (not "Sr." or initials), and when the
   original shows a skill that the vacancy also asks for, use the vacancy's exact wording for that skill.
9. List in "entities" every skill, job title, employer, qualification and certification you used.

Missing keywords (use only if truthful): {", ".join(missing_keywords) or "none"}

Return JSON:
{{"content": "", "entities": {{"skills": [""], "job_titles": [""], "employers": [""],
  "qualifications": [""], "certifications": [""]}}}}

{_job_block(job)}

PROFILE
{json.dumps(profile, ensure_ascii=False)}

ORIGINAL RESUME
{resume_text}"""


def restore_prompt(content, lost_lines, resume_text):
    """Second request, sent only when lines of the original did not make it into the rewritten resume."""
    lines = "\n".join(f"* {line}" for line in lost_lines)
    return f"""{SYSTEM_RULES}

The NEW RESUME below left out some information from the ORIGINAL RESUME. Return the NEW RESUME again with the
missing information put back where it belongs.

STRICT RULES
1. Keep everything that is already in the NEW RESUME, in the same format: headings in CAPITALS on their own line,
   entries as "Title | date", bullet points starting with "- ".
2. The missing lines were read from a PDF, so one sentence may be split over several lines. Join them, using the
   ORIGINAL RESUME to see what belongs together. Do not write the same thing twice.
3. If no section fits, add one with a clear heading such as REFERENCES. Do not add anything that is not in the original.
4. List in "entities" every skill, job title, employer, qualification and certification in the resume.

Return JSON:
{{"content": "", "entities": {{"skills": [""], "job_titles": [""], "employers": [""],
  "qualifications": [""], "certifications": [""]}}}}

MISSING LINES
{lines}

NEW RESUME
{content}

ORIGINAL RESUME
{resume_text}"""


def ranking_prompt(candidate, jobs):
    return f"""{SYSTEM_RULES}

Rank how well each vacancy suits the candidate. Give every vacancy a match score from 0 to 100 and one short
reason (at most 25 words) that names the skills or field that match or are missing. Only use the job ids given.

Return JSON: {{"results": [{{"job_id": 0, "score": 0, "reason": ""}}]}}

CANDIDATE
{json.dumps(candidate, ensure_ascii=False)}

VACANCIES
{json.dumps(jobs, ensure_ascii=False)}"""


def fair_plan_prompt(candidate, goals, employers, sessions):
    return f"""{SYSTEM_RULES}

The candidate is attending a career fair with these goals: {", ".join(goals)}.
1. For every employer, give a match score from 0 to 100 that fits the goals (for "find a job" weigh the roles
   and required skills; for "explore careers" weigh variety and company showcases; for "network" every booth
   has some value), the candidate's skills to highlight at the booth, their skill gaps for that employer,
   and one short reason. Use only the employer ids given.
2. Recommend the agenda sessions that address the skill gaps or the goals, with a short reason.
   Use only the session ids given.
3. Write a two-sentence summary.

Return JSON:
{{"employers": [{{"id": 0, "score": 0, "highlight_skills": [""], "skill_gaps": [""], "reason": ""}}],
 "sessions": [{{"id": 0, "reason": ""}}], "summary": ""}}

CANDIDATE
{json.dumps(candidate, ensure_ascii=False)}

EMPLOYERS
{json.dumps(employers, ensure_ascii=False)}

AGENDA SESSIONS
{json.dumps(sessions, ensure_ascii=False)}"""
