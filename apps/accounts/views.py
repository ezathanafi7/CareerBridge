"""Views for Module 1 - Account and Access: register, log in, log out, profiles and resumes."""
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.views.decorators.http import require_POST

from apps.core.decorators import employer_required, jobseeker_required
from apps.core.ratelimit import rate_limit

from .forms import (ChangePasswordForm, CompanyForm, ConfirmPasswordForm, JobSeekerProfileForm, LoginForm,
                    NewPasswordForm, PasswordResetRequestForm, RegisterForm)
from .security import (configured_providers, is_recently_authenticated, linked_accounts, mark_recently_authenticated,
                       recent_auth_required, sign_in_methods)
from .models import Resume, Role, User, UserManager
from .services import can_view_resume, create_profile_for, get_company, get_jobseeker_profile, save_resume


@rate_limit("register", limit=5, period_seconds=60 * 60)
def register(request):
    """F01 Register Account."""
    if request.user.is_authenticated:
        return redirect("core:dashboard")
    # ?role=employer (from "Create an employer account" links) only pre-selects the choice; the user can still change it
    preset = request.GET.get("role")
    initial = {"role": preset} if preset in (Role.JOB_SEEKER, Role.EMPLOYER) else None
    form = RegisterForm(request.POST or None, initial=initial)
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


# ---- Forgot password (F02 extension): Django's built-in reset views with CareerBridge pages ----------

class PasswordResetRequestView(auth_views.PasswordResetView):
    form_class = PasswordResetRequestForm
    template_name = "accounts/password_reset_form.html"
    email_template_name = "accounts/email/password_reset.txt"
    html_email_template_name = "accounts/email/password_reset.html"
    subject_template_name = "accounts/email/password_reset_subject.txt"
    success_url = reverse_lazy("accounts:password_reset_sent")


password_reset = rate_limit("password-reset", limit=10, period_seconds=60 * 60)(PasswordResetRequestView.as_view())

password_reset_sent = auth_views.PasswordResetDoneView.as_view(template_name="accounts/password_reset_sent.html")

password_reset_confirm = auth_views.PasswordResetConfirmView.as_view(
    form_class=NewPasswordForm,
    template_name="accounts/password_reset_confirm.html",
    success_url=reverse_lazy("accounts:password_reset_complete"),
)

password_reset_complete = auth_views.PasswordResetCompleteView.as_view(
    template_name="accounts/password_reset_complete.html")


# ---- Account security: sign-in methods, change or add a password, link or unlink Google and Microsoft ----

@login_required
def account_security(request):
    user = request.user
    linked = linked_accounts(user)
    providers = []
    for provider in configured_providers():
        account = linked.get(provider["id"])
        providers.append({**provider, "account": account,
                          "email": (account.extra_data.get("email") or account.extra_data.get("mail")
                                    or account.extra_data.get("userPrincipalName")) if account else ""})
    # A provider linked earlier stays listed (so it can be unlinked) even if its keys were later removed from .env
    shown = {p["id"] for p in providers}
    for provider_id, account in linked.items():
        if provider_id not in shown:
            providers.append({"id": provider_id, "name": provider_id.title(), "account": account, "email": "",
                              "login_url": ""})

    change_form = ChangePasswordForm(user) if user.has_usable_password() else None
    set_form = None if user.has_usable_password() else NewPasswordForm(user)
    if request.method == "POST":
        if request.POST.get("action") == "change" and change_form is not None:
            change_form = ChangePasswordForm(user, request.POST)
            if change_form.is_valid():
                change_form.save()
                update_session_auth_hash(request, user)  # stay signed in here; other devices are signed out
                mark_recently_authenticated(request)
                messages.success(request, "Your password has been changed. Other devices have been signed out.")
                return redirect("accounts:security")
        elif request.POST.get("action") == "set" and set_form is not None:
            if not is_recently_authenticated(request):
                return redirect(f"{reverse('accounts:confirm_identity')}?next={reverse('accounts:security')}")
            set_form = NewPasswordForm(user, request.POST)
            if set_form.is_valid():
                set_form.save()
                update_session_auth_hash(request, user)
                messages.success(request, "Password added. You can now also sign in with your email and password.")
                return redirect("accounts:security")
    return render(request, "accounts/security.html", {
        "providers": providers, "change_form": change_form, "set_form": set_form,
        "recently_authenticated": is_recently_authenticated(request),
        "methods": sign_in_methods(user),
    })


@login_required
def confirm_identity(request):
    """'Confirm it's you' before a sensitive change. Password accounts type their password;
    Google or Microsoft accounts sign in with their provider again."""
    next_url = request.GET.get("next", "")
    if not (next_url.startswith("/") and not next_url.startswith("//")):
        next_url = reverse("accounts:security")
    form = ConfirmPasswordForm(request.user, request.POST or None) if request.user.has_usable_password() else None
    if request.method == "POST" and form is not None and form.is_valid():
        mark_recently_authenticated(request)
        return redirect(next_url)
    linked = linked_accounts(request.user)
    providers = [p for p in configured_providers() if p["id"] in linked]
    return render(request, "accounts/confirm_identity.html", {"form": form, "providers": providers,
                                                              "next_url": next_url})


@require_POST
@login_required
@recent_auth_required
def unlink_provider(request, provider):
    account = linked_accounts(request.user).get(provider)
    if account is None:
        raise Http404
    if sign_in_methods(request.user) <= 1:  # never remove the last way to sign in
        messages.error(request, f"Add a password or link another account before you unlink {account.get_provider().name}, "
                                "otherwise you could not sign in any more.")
        return redirect("accounts:security")
    name = account.get_provider().name
    account.delete()
    messages.success(request, f"{name} sign-in has been unlinked from your account.")
    return redirect("accounts:security")


def account_inactive(request):
    """Shown when a deactivated account tries to sign in with Google or Microsoft (REQ_F010)."""
    return render(request, "account/account_inactive.html", status=403)
