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
    rubric = "\n".join(f"- {name} ({weight} points): {rule}" for name, (weight, rule) in RUBRIC.items())
    return f"""{SYSTEM_RULES}

Evaluate how well this resume would pass an applicant tracking system for the vacancy below.
Score each criterion from 0 to 100 using this rubric:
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
2. Plain text, single column. Headings in CAPITALS on their own line, in this order where there is content:
   CONTACT, SUMMARY, SKILLS, EXPERIENCE, PROJECTS, EDUCATION, CERTIFICATIONS.
3. Bullet points start with "- " and an action verb. No tables, columns, icons or graphics.
4. List in "entities" every skill, job title, employer, qualification and certification you used.

Missing keywords (use only if truthful): {", ".join(missing_keywords) or "none"}

Return JSON:
{{"content": "", "entities": {{"skills": [""], "job_titles": [""], "employers": [""],
  "qualifications": [""], "certifications": [""]}}}}

{_job_block(job)}

PROFILE
{json.dumps(profile, ensure_ascii=False)}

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
