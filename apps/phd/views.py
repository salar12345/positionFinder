from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.ratelimit import rate_limit

from . import services
from .email_draft import build_draft
from .fields import FIELDS
from .forms import PhdSearchForm
from .links import find_email_links, opening_links
from .models import PhdSearch
from .openalex import OpenAlexError, regions
from .orcid import public_email


def _search(request, pk):
    return get_object_or_404(PhdSearch.objects.for_user(request.user), pk=pk)


@login_required
@require_http_methods(["GET", "POST"])
@rate_limit("phd", 10, 3600)
def phd_home(request):
    if request.method == "POST":
        form = PhdSearchForm(request.POST)
        if form.is_valid():
            try:
                search, created = services.start_phd_search(request.user, form.search_data())
            except ValidationError as exc:
                messages.error(request, " ".join(exc.messages))
                return redirect("phd:home")
            if not created:
                messages.info(request, "You already have a PhD search running. Here it is.")
            return redirect("phd:detail", pk=search.pk)
    else:
        form = PhdSearchForm()
    searches = PhdSearch.objects.for_user(request.user)
    return render(
        request, "phd/home.html", {"form": form, "searches": searches, "field_labels": FIELDS}
    )


@login_required
@require_GET
def phd_regions(request):
    """HTMX: <option>s of provinces/states for the chosen country."""
    code = (request.GET.get("country_code") or "").strip()
    names = []
    if len(code) == 2 and code.isalpha():
        try:
            names = regions(code)
        except OpenAlexError:
            names = []
    return render(request, "phd/_regions.html", {"regions": names})


def _detail_context(search):
    keywords = [FIELDS[f].keywords for f in search.fields if f in FIELDS]
    universities = list(search.universities.select_related("university"))
    for row in universities:
        row.links = opening_links(row.university, keywords)
    return {
        "search": search,
        "field_labels": [FIELDS[f].label for f in search.fields if f in FIELDS],
        "universities": universities,
        "professors": search.professors.select_related("professor__university"),
        "in_progress": search.status in services.IN_PROGRESS,
        "stale": services.is_stale(search),
    }


@login_required
@require_GET
def phd_detail(request, pk):
    return render(request, "phd/detail.html", _detail_context(_search(request, pk)))


@login_required
@require_GET
def phd_status(request, pk):
    search = _search(request, pk)
    if search.status not in services.IN_PROGRESS or services.is_stale(search):
        response = HttpResponse("")
        response["HX-Refresh"] = "true"
        return response
    return render(request, "phd/_status.html", {"search": search, "in_progress": True})


@login_required
@require_GET
def phd_email(request, pk, prof_id):
    search = _search(request, pk)
    row = get_object_or_404(
        search.professors.select_related("professor__university"), professor_id=prof_id
    )
    to_email = public_email(row.professor.orcid) if row.professor.orcid else ""
    draft = build_draft(search, row, to_email=to_email, sender_email=request.user.email)
    return render(
        request,
        "phd/email.html",
        {
            "search": search,
            "row": row,
            "draft": draft,
            "find_links": find_email_links(row.professor),
        },
    )


@login_required
@require_POST
def phd_delete(request, pk):
    _search(request, pk).delete()
    messages.success(request, "PhD search deleted.")
    return redirect("phd:home")
