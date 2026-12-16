from django.contrib import admin

from .models import AgendaSession, CareerFair, FairParticipation, FairRegistration


class SessionInline(admin.TabularInline):
    model = AgendaSession
    extra = 0


@admin.register(CareerFair)
class CareerFairAdmin(admin.ModelAdmin):
    list_display = ("name", "date", "status", "registration_deadline", "capacity")
    list_filter = ("status",)
    inlines = [SessionInline]


@admin.register(FairParticipation)
class FairParticipationAdmin(admin.ModelAdmin):
    list_display = ("company", "fair", "booth_purpose", "status", "booth_number")
    list_filter = ("status", "fair")


@admin.register(FairRegistration)
class FairRegistrationAdmin(admin.ModelAdmin):
    list_display = ("job_seeker", "fair", "registered_at")
    list_filter = ("fair",)
