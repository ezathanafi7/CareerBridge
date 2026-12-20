"""Companies page and company profile pages, open to everyone (linked from jobs and career fairs)."""
from django.shortcuts import get_object_or_404, render

from apps.career_fairs.models import ParticipationStatus
from apps.career_fairs.services import upcoming_fairs
from apps.core.pagination import paginate

from .forms import CompanySearchForm
from .models import JobPosting
from .services import listed_companies, search_companies


def company_list(request):
    form = CompanySearchForm(request.GET or None)
    form.is_valid()
    companies = search_companies(form.cleaned_data if form.is_bound else {})
    return render(request, "jobs/company_list.html", {"form": form, "page_obj": paginate(request, companies, 12)})


def company_detail(request, id):
    company = get_object_or_404(listed_companies(), id=id)
    jobs = JobPosting.objects.visible().filter(employer=company).select_related("employer").order_by("-published_at")
    fairs = (upcoming_fairs().filter(participations__company=company,
                                     participations__status=ParticipationStatus.APPROVED)
             .distinct().order_by("date"))
    return render(request, "jobs/company_detail.html", {"company": company, "jobs": jobs, "fairs": fairs})
