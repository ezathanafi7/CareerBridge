"""Views for Module 1 - Account and Access: register, log in, log out, profiles and resumes."""
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.core.decorators import employer_required, jobseeker_required
from apps.core.ratelimit import rate_limit

from .forms import CompanyForm, JobSeekerProfileForm, LoginForm, RegisterForm
from .models import Resume, User, UserManager
from .services import can_view_resume, create_profile_for, get_company, get_jobseeker_profile, save_resume


@rate_limit("register", limit=5, period_seconds=60 * 60)
def register(request):
    """F01 Register Account."""
    if request.user.is_authenticated:
        return redirect("core:dashboard")
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():  # the user and their profile are saved together, or not at all
            user = form.save()
            create_profile_for(user, form.cleaned_data.get("company_name", "").strip())
        messages.success(request, "Account created successfully. Please log in.")
        return redirect("accounts:login")
    return render(request, "accounts/register.html", {"form": form})


def login_view(request):
    """F02 Log In: opens the dashboard of the user's role."""
    if request.user.is_authenticated:
        return redirect("core:dashboard")
    form = LoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        email = UserManager.normalize_email(form.cleaned_data["email"])
        password = form.cleaned_data["password"]
        user = authenticate(request, username=email, password=password)
        if user is not None:
            login(request, user)
            next_url = request.GET.get("next", "")
            if next_url.startswith("/") and not next_url.startswith("//"):  # only links on this site
                return redirect(next_url)
            return redirect("core:dashboard")

        # Correct password but deactivated account: say so (REQ_F010).
        account = User.objects.filter(email=email, is_active=False).first()
        if account and account.check_password(password):
            messages.error(request, "This account has been deactivated. Please contact the administrator.")
        else:
            # Same message for "no such email" and "wrong password" (REQ_F009)
            messages.error(request, "Invalid email or password.")
    return render(request, "accounts/login.html", {"form": form})


@require_POST
def logout_view(request):
    """F05 Log Out: ends the session and returns to the login page."""
    logout(request)
    messages.info(request, "You have been logged out.")
    return redirect("accounts:login")


@jobseeker_required
def edit_profile(request):
    """F03 Manage Job Seeker Profile, including the profile resume."""
    profile = get_jobseeker_profile(request.user)
    form = JobSeekerProfileForm(request.POST or None, request.FILES or None, instance=profile)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            form.save()
            request.user.full_name = form.cleaned_data["full_name"]
            request.user.save(update_fields=["full_name"])
            if form.cleaned_data.get("resume"):
                resume = save_resume(profile, form.cleaned_data["resume"])
                if not resume.has_text:
                    messages.warning(request, "Your resume was saved, but no text could be read from it. "
                                              "AI analysis needs a text-based PDF, not a scanned image.")
        messages.success(request, "Profile updated.")
        return redirect("accounts:profile")
    return render(request, "accounts/profile_form.html", {
        "form": form, "profile": profile, "profile_resume": profile.profile_resume,
    })


@employer_required
def edit_company(request):
    """F04 Manage Company Profile. An employer can only ever reach their own company."""
    company = get_company(request.user)
    form = CompanyForm(request.POST or None, request.FILES or None, instance=company)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Company profile updated.")
        return redirect("accounts:company")
    return render(request, "accounts/company_form.html", {"form": form, "company": company})


def download_resume(request, id):
    """Resumes are private: served only to people allowed to see them (REQ_F017, REQ_F053)."""
    resume = get_object_or_404(Resume.objects.select_related("owner__user"), id=id)
    if not can_view_resume(request.user, resume):
        raise Http404
    return FileResponse(resume.file.open("rb"), as_attachment=False, filename=resume.original_name,
                        content_type="application/pdf")
