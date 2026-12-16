"""Helpers that create test data quickly. Used only by the tests.py files of each app."""
from datetime import time, timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.accounts.services import create_profile_for, save_resume
from apps.career_fairs.models import CareerFair, FairStatus
from apps.core.choices import FieldOfStudy
from apps.core.pdf import build_resume_pdf
from apps.jobs.models import JobPosting, JobStatus

PASSWORD = "Str0ng-Passw0rd!"

SAMPLE_RESUME = """SUMMARY
Final-year computing student.
SKILLS
Python, Django, SQL
EXPERIENCE
- Built 2 web apps with Django
EDUCATION
Bachelor of IT, UniKL
student@example.com 012-345 6789"""


def pdf_upload(text=SAMPLE_RESUME, name="resume.pdf"):
    return SimpleUploadedFile(name, build_resume_pdf("Resume", text), content_type="application/pdf")


def make_user(role, email=None, name="Test User", company_name="Test Company"):
    email = email or f"{role}{User.objects.count() + 1}@example.com"
    user = User.objects.create_user(email=email, password=PASSWORD, full_name=name, role=role)
    create_profile_for(user, company_name)
    return user


def make_jobseeker(email=None, skills="Python, Django, SQL", with_resume=True):
    user = make_user(Role.JOB_SEEKER, email, name="Siti Job Seeker")
    profile = user.jobseeker_profile
    profile.skills, profile.field_of_study, profile.education_level = skills, FieldOfStudy.COMPUTING, "degree"
    profile.save()
    if with_resume:
        save_resume(profile, pdf_upload())
    return user


def make_employer(email=None, company_name="Acme Sdn Bhd"):
    user = make_user(Role.EMPLOYER, email, name="Ali Employer", company_name=company_name)
    company = user.company
    company.description, company.contact_email, company.location = "We build software.", "hr@acme.test", "KL"
    company.save()
    return user


def make_admin(email="admin@example.com"):
    return User.objects.create_superuser(email=email, password=PASSWORD, full_name="Admin")


def make_job(employer, title="Backend Developer", skills="Python, Django, Docker", status=JobStatus.PUBLISHED,
             days=30, **extra):
    fields = {"description": "Build APIs.", "field_of_study": FieldOfStudy.COMPUTING, "location": "Kuala Lumpur",
              **extra}
    return JobPosting.objects.create(employer=employer.company, title=title, skills_required=skills, status=status,
                                     closing_date=timezone.localdate() + timedelta(days=days), **fields)


def make_fair(days=20, status=FairStatus.PUBLISHED, deadline_days=None, **extra):
    today = timezone.localdate()
    return CareerFair.objects.create(
        name="Career Fair", description="A fair.", date=today + timedelta(days=days), start_time=time(9),
        end_time=time(17), venue="Hall", status=status,
        registration_deadline=today + timedelta(days=deadline_days if deadline_days is not None else days - 2),
        **extra)
