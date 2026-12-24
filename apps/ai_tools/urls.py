from django.urls import path

from .views import analysis, fair_prep, recommendations, skill_check, verified_resume

app_name = "ai_tools"

urlpatterns = [
    # F15
    path("analyse/", analysis.analyse, name="analyse"),
    path("analyse/job/<int:job_id>/", analysis.analyse_job, name="analyse_job"),
    path("analyses/", analysis.analysis_history, name="analysis_history"),
    path("analyses/<int:id>/", analysis.analysis_detail, name="analysis_detail"),
    # F16
    path("analyses/<int:analysis_id>/verified-resume/", verified_resume.generate, name="generate_verified"),
    path("verified-resumes/<int:id>/", verified_resume.verified_detail, name="verified_detail"),
    path("verified-resumes/<int:id>/edit/", verified_resume.edit, name="verified_edit"),
    path("verified-resumes/<int:id>/flags/<int:flag_id>/", verified_resume.flag, name="verified_flag"),
    path("verified-resumes/<int:id>/rescore/", verified_resume.rescore_view, name="verified_rescore"),
    path("verified-resumes/<int:id>/download/", verified_resume.download, name="verified_download"),
    # F17
    path("recommended-jobs/", recommendations.recommended_jobs, name="recommended_jobs"),
    path("recommended-jobs/update/", recommendations.recommended_jobs_update, name="recommended_jobs_update"),
    # F18
    path("fair-prep/", fair_prep.fair_prep_list, name="fair_prep_list"),
    path("fair-prep/<int:registration_id>/", fair_prep.fair_prep, name="fair_prep"),
    # Skills box of the vacancy, profile and career fair forms
    path("import-skills/", skill_check.import_skills, name="import_skills"),
    path("check-skills/", skill_check.check_skills, name="check_skills"),
]
