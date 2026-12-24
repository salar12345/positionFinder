from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.choices import RemoteType
from apps.core.ratelimit import rate_limit

from . import alerts, services
from .forms import SearchForm
from .models import Alert, SearchRequest

PAGE_SIZE = 20


def _search(request, pk):
    return get_object_or_404(SearchRequest.objects.for_user(request.user), pk=pk)


@login_required
@require_http_methods(["GET", "POST"])
@rate_limit("search", 20, 3600)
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
    return render(
        request,
        "searches/list.html",
        {"form": form, "searches": searches, "alerts": Alert.objects.for_user(request.user)},
    )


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
            "frequencies": Alert.Frequency.choices,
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


# --- alerts --------------------------------------------------------------------------------


@login_required
@require_POST
@rate_limit("alert", 20, 3600)
def alert_create(request, pk):
    """Save a search's filters as an email alert."""
    search = _search(request, pk)
    frequency = request.POST.get("frequency", Alert.Frequency.DAILY)
    if frequency not in Alert.Frequency.values:
        frequency = Alert.Frequency.DAILY
    try:
        alerts.create_alert(request.user, search.filters, frequency)
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, f"Done. We'll email you new matches ({frequency}).")
    return redirect("searches:detail", pk=pk)


@login_required
@require_POST
def alert_toggle(request, alert_id):
    alert = get_object_or_404(Alert.objects.for_user(request.user), pk=alert_id)
    alert.is_active = not alert.is_active
    if alert.is_active:
        alert.last_run_at = timezone.now()  # don't send everything collected while paused
    alert.save(update_fields=["is_active", "last_run_at", "updated_at"])
    return redirect("searches:list")


@login_required
@require_POST
def alert_delete(request, alert_id):
    get_object_or_404(Alert.objects.for_user(request.user), pk=alert_id).delete()
    messages.success(request, "Alert deleted.")
    return redirect("searches:list")


@require_http_methods(["GET", "POST"])
def alert_unsubscribe(request, token):
    """One-click unsubscribe from an email; works without logging in."""
    alert = alerts.alert_from_token(token)
    done = False
    if request.method == "POST" and alert is not None:
        alert.is_active = False
        alert.save(update_fields=["is_active", "updated_at"])
        done = True
    return render(request, "searches/unsubscribe.html", {"alert": alert, "done": done})
