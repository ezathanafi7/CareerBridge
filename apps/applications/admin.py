from django.contrib import admin

from .models import Application, ApplicationStatusHistory


class HistoryInline(admin.TabularInline):
    model = ApplicationStatusHistory
    extra = 0
    readonly_fields = ("old_status", "new_status", "changed_by", "changed_at")


@admin.register(Application)
class ApplicationAdmin(admin.ModelAdmin):
    list_display = ("applicant", "job", "status", "submitted_at")
    list_filter = ("status",)
    inlines = [HistoryInline]
