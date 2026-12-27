"""Views for Module 6 - Administration (Admin only)."""
from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.models import User
from apps.ai_tools.models import AISettingChange, AISettings
from apps.core.decorators import admin_required
from apps.core.models import ConcernReport
from apps.core.pagination import paginate
from apps.jobs.models import JobPosting

from .forms import (AISettingsForm, ApplicationFilterForm, ConcernFilterForm, HidePostingForm, PostingFilterForm,
                    UserFilterForm)
from .services import (dashboard_stats, delete_account, hide_posting, restore_posting, save_ai_settings,
                       search_applications, search_postings, search_users)


# ---- F19 Access Admin Dashboard ------------------------------------------------------------------

@admin_required
def dashboard(request):
    return render(request, "administration/dashboard.html", dashboard_stats())


# ---- F20 Manage Users -------------------------------------------------------------------------------

@admin_required
def user_list(request):
    form = UserFilterForm(request.GET or None)
    form.is_valid()
    users = search_users(form.cleaned_data if form.is_bound else {})
    return render(request, "administration/user_list.html", {"form": form, "page_obj": paginate(request, users, 20)})


@admin_required
def user_detail(request, id):
    account = get_object_or_404(User, id=id)
    context = {"account": account}
    if account.is_job_seeker and hasattr(account, "jobseeker_profile"):
        profile = account.jobseeker_profile
        context.update(profile=profile, num_applications=profile.applications.count())
    elif account.is_employer and hasattr(account, "company"):
        context.update(company=account.company, num_postings=account.company.job_postings.count())
    return render(request, "administration/user_detail.html", context)


def _refuse_self(request, account, action):
    if account == request.user:
        messages.error(request, f"You cannot {action} your own account.")
        return True
    return False


@admin_required
@require_POST
def set_active(request, id, active):
    """Deactivate (REQ_F193) or reactivate (REQ_F194) an account."""
    account = get_object_or_404(User, id=id)
    if not _refuse_self(request, account, "deactivate" if not active else "change"):
        account.is_active = active
        account.save(update_fields=["is_active"])
        messages.success(request, f"{account.email} has been {'reactivated' if active else 'deactivated'}.")
    return redirect("administration:user_detail", id=account.id)


@admin_required
def delete_user(request, id):
    """REQ_F195: a confirmation page first; the Admin cannot delete their own account."""
    account = get_object_or_404(User, id=id)
    if _refuse_self(request, account, "delete"):
        return redirect("administration:user_detail", id=account.id)
    if request.method == "POST":
        email = account.email
        delete_account(account)
        messages.success(request, f"The account {email} has been deleted.")
        return redirect("administration:users")
    return render(request, "administration/user_confirm_delete.html", {"account": account})


# ---- F21 Moderate Job Postings ------------------------------------------------------------------------

@admin_required
def posting_list(request):
    form = PostingFilterForm(request.GET or None)
    form.is_valid()
    postings = search_postings(form.cleaned_data if form.is_bound else {})
    return render(request, "administration/posting_list.html",
                  {"form": form, "page_obj": paginate(request, postings, 20)})


@admin_required
def posting_detail(request, id):
    posting = get_object_or_404(JobPosting.objects.select_related("employer", "hidden_by"), id=id)
    form = HidePostingForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        hide_posting(posting, form.cleaned_data["reason"], request.user)
        messages.success(request, f"{posting.title} is now hidden from job seekers.")
        return redirect("administration:posting_detail", id=posting.id)
    return render(request, "administration/posting_detail.html", {
        "job": posting, "form": form, "num_applications": posting.applications.count(),
    })


@admin_required
@require_POST
def restore_posting_view(request, id):
    posting = get_object_or_404(JobPosting, id=id)
    restore_posting(posting)
    messages.success(request, f"{posting.title} has been restored.")
    return redirect("administration:posting_detail", id=posting.id)


# ---- Applications (read-only overview, opened from the dashboard) --------------------------------------

@admin_required
def application_list(request):
    form = ApplicationFilterForm(request.GET or None)
    form.is_valid()
    applications = search_applications(form.cleaned_data if form.is_bound else {})
    return render(request, "administration/application_list.html",
                  {"form": form, "page_obj": paginate(request, applications, 20)})


# ---- F22 Configure AI Settings ---------------------------------------------------------------------------

@admin_required
def ai_settings(request):
    form = AISettingsForm(request.POST or None, instance=AISettings.load())
    if request.method == "POST":
        if form.is_valid():
            count = save_ai_settings(form, request.user)
            messages.success(request, f"AI settings saved ({count} change{'s' if count != 1 else ''}).")
            return redirect("administration:ai_settings")
        messages.error(request, "Please correct the highlighted value.")
    return render(request, "administration/ai_settings.html", {
        "form": form, "changes": AISettingChange.objects.select_related("changed_by")[:20],
    })


# ---- F24 Report a Concern: review reported concerns -----------------------------------------------------

@admin_required
def concern_list(request):
    """Reported concerns, searched and filtered by status (REQ_F211)."""
    form = ConcernFilterForm(request.GET or None)
    data = form.cleaned_data if form.is_valid() else {}
    concerns = ConcernReport.objects.select_related("user")
    keyword = (data.get("q") or "").strip()
    if keyword:
        concerns = concerns.filter(Q(name__icontains=keyword) | Q(email__icontains=keyword)
                                   | Q(message__icontains=keyword))
    if data.get("status"):
        concerns = concerns.filter(status=data["status"])
    # The id breaks ties when two concerns were saved at the same moment
    concerns = concerns.order_by(*(("created_at", "id") if data.get("sort") == "oldest" else ("-created_at", "-id")))
    return render(request, "administration/concern_list.html",
                  {"form": form, "page_obj": paginate(request, concerns, 20)})


@admin_required
def concern_detail(request, id):
    """Read one concern, and mark it resolved or new again (REQ_F211)."""
    concern = get_object_or_404(ConcernReport.objects.select_related("user", "resolved_by"), id=id)
    if request.method == "POST":
        if request.POST.get("action") == "resolve":
            concern.status = ConcernReport.Status.RESOLVED
            concern.resolved_at = timezone.now()
            concern.resolved_by = request.user
            messages.success(request, "Marked as resolved.")
        else:
            concern.status = ConcernReport.Status.NEW
            concern.resolved_at = None
            concern.resolved_by = None
            messages.success(request, "Marked as new again.")
        concern.save(update_fields=["status", "resolved_at", "resolved_by"])
        return redirect("administration:concern_detail", id=concern.id)
    return render(request, "administration/concern_detail.html", {"concern": concern})
