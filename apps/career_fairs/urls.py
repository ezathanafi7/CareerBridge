from django.urls import path

from .views import employer, jobseeker, manage

app_name = "career_fairs"

urlpatterns = [
    # Everyone / job seekers (F11)
    path("", jobseeker.fair_list, name="list"),
    path("<int:id>/", jobseeker.fair_detail, name="detail"),
    path("<int:id>/register/", jobseeker.register, name="register"),
    path("<int:id>/calendar.ics", jobseeker.fair_calendar, name="calendar"),
    path("my-registrations/", jobseeker.my_registrations, name="my_registrations"),
    path("my-registrations/<int:id>/cancel/", jobseeker.cancel_registration, name="cancel_registration"),
    # Employers (F12)
    path("for-employers/", employer.employer_open_fairs, name="employer_open"),
    path("participation/", employer.employer_fairs, name="employer_fairs"),
    path("<int:id>/join/", employer.join_fair, name="join"),
    path("participation/<int:id>/edit/", employer.edit_participation, name="edit_participation"),
    path("participation/<int:id>/withdraw/", employer.withdraw, name="withdraw"),
    # Admin (F13, F14)
    path("manage/", manage.manage_fairs, name="manage_fairs"),
    path("manage/new/", manage.create_fair, name="create_fair"),
    path("manage/<int:id>/", manage.manage_fair, name="manage_fair"),
    path("manage/<int:id>/edit/", manage.edit_fair, name="edit_fair"),
    path("manage/<int:id>/delete/", manage.delete_fair, name="delete_fair"),
    path("manage/<int:id>/publish/", manage.publish_fair, name="publish_fair"),
    path("manage/<int:id>/cancel/", manage.cancel_fair, name="cancel_fair"),
    path("manage/<int:fair_id>/sessions/new/", manage.session_form, name="add_session"),
    path("manage/<int:fair_id>/sessions/<int:session_id>/edit/", manage.session_form, name="edit_session"),
    path("manage/<int:fair_id>/sessions/<int:session_id>/delete/", manage.delete_session, name="delete_session"),
    path("manage/<int:id>/participants/", manage.participants, name="participants"),
    path("manage/participants/<int:id>/decide/", manage.decide, name="decide"),
    path("manage/<int:id>/registrations/", manage.registrations, name="registrations"),
    path("manage/<int:id>/registrations.csv", manage.export_registrations, name="export_registrations"),
]
