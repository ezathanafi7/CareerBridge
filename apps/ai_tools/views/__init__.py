"""AI tool views, one file per feature:

- analysis.py         : F15 Analyse and Evaluate Resume (and the analysis history)
- verified_resume.py  : F16 Generate Verified Resume
- recommendations.py  : F17 View Recommended Jobs
- fair_prep.py        : F18 Prepare for Career Fair with AI
- skill_check.py      : "Check with AI" and "Import from resume" beside the skills boxes
"""
from django.shortcuts import render

from ..models import AISettings


def feature_disabled(request, feature_label):
    """REQ_F145: tell the job seeker the Admin has switched this AI feature off."""
    return render(request, "ai_tools/feature_disabled.html", {"feature": feature_label})


def ai_settings():
    return AISettings.load()
