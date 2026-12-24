from django.contrib import admin

from .models import AIRequestLog, AISettingChange, AISettings, FairItemLabel, FairPlan, ResumeAnalysis, VerifiedResume

admin.site.register(AISettings)


@admin.register(AISettingChange)
class AISettingChangeAdmin(admin.ModelAdmin):
    list_display = ("setting", "old_value", "new_value", "changed_by", "changed_at")


@admin.register(AIRequestLog)
class AIRequestLogAdmin(admin.ModelAdmin):
    list_display = ("feature", "provider", "succeeded", "error", "duration_ms", "created_at")
    list_filter = ("feature", "succeeded")


@admin.register(ResumeAnalysis)
class ResumeAnalysisAdmin(admin.ModelAdmin):
    list_display = ("job_seeker", "job_title", "overall_score", "provider", "created_at")


@admin.register(VerifiedResume)
class VerifiedResumeAdmin(admin.ModelAdmin):
    list_display = ("job_seeker", "version", "new_score", "created_at")


@admin.register(FairItemLabel)
class FairItemLabelAdmin(admin.ModelAdmin):
    list_display = ("title", "kind", "goals", "skills", "created_at")
    list_filter = ("kind",)


@admin.register(FairPlan)
class FairPlanAdmin(admin.ModelAdmin):
    list_display = ("registration", "provider", "generated_at")
