"""Split long lists into pages: ?page=2 in the URL picks the page."""
from django.core.paginator import Paginator


def paginate(request, queryset, per_page=12):
    """get_page() never crashes: ?page=abc gives page 1, ?page=999 gives the last page."""
    paginator = Paginator(queryset, per_page)
    page_obj = paginator.get_page(request.GET.get("page"))
    page_obj.elided_range = paginator.get_elided_page_range(page_obj.number, on_each_side=2, on_ends=1)
    return page_obj
