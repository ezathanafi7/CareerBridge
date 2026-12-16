"""Business rules for Module 1, kept out of the views so they can be reused and tested."""
from django.db import transaction

from apps.core.pdf import extract_pdf_text

from .models import Company, JobSeekerProfile, Resume, Role


@transaction.atomic
def create_profile_for(user, company_name=""):
    """Every new user gets the profile that matches their role, in the same transaction."""
    if user.role == Role.EMPLOYER:
        return Company.objects.create(user=user, company_name=company_name or user.full_name)
    if user.role == Role.JOB_SEEKER:
        return JobSeekerProfile.objects.create(user=user)
    return None


def login_attempt_username(request, credentials):
    """The email that django-axes counts failed logins against, in lowercase so 'A@x.com' and 'a@x.com'
    share one counter."""
    email = (credentials or {}).get("username") or request.POST.get("email", "")
    return email.strip().lower()


def get_jobseeker_profile(user):
    profile, _ = JobSeekerProfile.objects.get_or_create(user=user)
    return profile


def get_company(user):
    company, _ = Company.objects.get_or_create(user=user, defaults={"company_name": user.full_name or user.email})
    return company


@transaction.atomic
def save_resume(profile, uploaded_file, make_profile_resume=True):
    """Store an uploaded PDF and its text. Old resumes stay, so earlier applications keep theirs (REQ_F015)."""
    text = extract_pdf_text(uploaded_file)
    if make_profile_resume:
        profile.resumes.filter(is_profile_resume=True).update(is_profile_resume=False)
    return Resume.objects.create(
        owner=profile,
        file=uploaded_file,
        original_name=uploaded_file.name[:255],
        extracted_text=text,
        is_profile_resume=make_profile_resume,
    )


def can_view_resume(user, resume):
    """Owner, the Admin, or an employer who received an application with this resume (REQ_F017)."""
    if not user.is_authenticated:
        return False
    if user.is_portal_admin or resume.owner.user_id == user.id:
        return True
    if user.is_employer:
        return resume.applications.filter(job__employer__user=user).exists()
    return False
