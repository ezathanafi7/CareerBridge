from django.contrib import admin

from .models import JobPosting


@admin.register(JobPosting)
class JobPostingAdmin(admin.ModelAdmin):
    list_display = ("title", "employer", "status", "is_hidden", "closing_date", "created_at")
    list_filter = ("status", "is_hidden", "job_type", "field_of_study")
    search_fields = ("title", "employer__company_name")
