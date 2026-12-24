from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.choices import RemoteType

from . import services
from .forms import SearchForm
from .models import SearchRequest

PAGE_SIZE = 20


def _search(request, pk):
    return get_object_or_404(SearchRequest.objects.for_user(request.user), pk=pk)


@login_required
@require_http_methods(["GET", "POST"])
def search_list(request):
    if request.method == "POST":
        form = SearchForm(request.POST)
        if form.is_valid():
            try:
                search, created = services.start_search(request.user, form.cleaned_data)
            except ValidationError as exc:
                messages.error(request, " ".join(exc.messages))
                too_empty = services.PROFILE_TOO_EMPTY in exc.messages
                return redirect("resumes:profile" if too_empty else "searches:list")
            if not created:
                messages.info(request, "You already have a search running. Here it is.")
            return redirect("searches:detail", pk=search.pk)
    else:
        form = SearchForm()
    searches = SearchRequest.objects.for_user(request.user).annotate(result_count=Count("results"))
    return render(request, "searches/list.html", {"form": form, "searches": searches})


@login_required
@require_GET
def search_detail(request, pk):
    search = _search(request, pk)
    results = services.filter_results(search, request.GET)
    page = Paginator(results, PAGE_SIZE).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    return render(
        request,
        "searches/detail.html",
        {
            "search": search,
            "runs": search.source_runs.select_related("source").order_by("source__name"),
            "stale": services.is_stale(search),
            "page": page,
            "total": search.results.count(),
            "query": query.urlencode(),
            "remote_types": RemoteType.choices,
            "in_progress": search.status in services.IN_PROGRESS,
        },
    )


@login_required
@require_GET
def search_status(request, pk):
    """HTMX polling fragment; when the search finishes, the browser reloads the page."""
    search = _search(request, pk)
    if search.status not in services.IN_PROGRESS or services.is_stale(search):
        response = HttpResponse("")
        response["HX-Refresh"] = "true"
        return response
    return render(
        request,
        "searches/_status.html",
        {
            "search": search,
            "runs": search.source_runs.select_related("source").order_by("source__name"),
            "in_progress": True,
        },
    )


@login_required
@require_POST
def search_delete(request, pk):
    _search(request, pk).delete()
    messages.success(request, "Search deleted.")
    return redirect("searches:list")
