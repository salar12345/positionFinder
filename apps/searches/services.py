"""Search orchestration: create a search, make sure sources have data, rank, store results."""

from __future__ import annotations

import contextlib
import logging
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.jobs.models import Job
from apps.matching.ranking import DEFAULT_MIN_SCORE, rank_jobs
from apps.sources.ingest import ingest_source
from apps.sources.models import Source

from .models import SearchRequest, SearchResult, SourceRun

logger = logging.getLogger(__name__)

MIN_DESCRIPTION_CHARS = 30
MAX_RESULTS = 200
KEEP_SEARCHES = 20
IN_PROGRESS = (SearchRequest.Status.PENDING, SearchRequest.Status.RUNNING)
REUSE_WINDOW = timedelta(minutes=5)
STALE_SEARCH_AFTER = timedelta(minutes=5)
POSTED_WITHIN_CHOICES = (1, 7, 30)

PROFILE_TOO_EMPTY = (
    "Add at least a job title, a skill, or a short description (30+ characters) to your profile "
    "before searching."
)


def profile_ready(profile) -> bool:
    return bool(
        profile.titles
        or profile.skills
        or len((profile.description or "").strip()) >= MIN_DESCRIPTION_CHARS
    )


def clean_filters(raw: dict, enabled_keys: list[str]) -> dict:
    """Keep only known filters with valid values."""
    filters: dict = {"remote_only": bool(raw.get("remote_only"))}
    days = raw.get("posted_within_days")
    if days not in (None, ""):
        if int(days) not in POSTED_WITHIN_CHOICES:
            raise ValidationError(f"posted_within_days must be one of {POSTED_WITHIN_CHOICES}.")
        filters["posted_within_days"] = int(days)
    sources = [s for s in raw.get("sources") or [] if s]
    unknown = sorted(set(sources) - set(enabled_keys))
    if unknown:
        raise ValidationError(f"Unknown or disabled sources: {', '.join(unknown)}.")
    if sources:
        filters["sources"] = sorted(set(sources))
    min_score = raw.get("min_score")
    filters["min_score"] = DEFAULT_MIN_SCORE if min_score in (None, "") else float(min_score)
    if not 0 <= filters["min_score"] <= 100:
        raise ValidationError("min_score must be between 0 and 100.")
    return filters


def enabled_sources():
    return Source.objects.filter(enabled=True).order_by("name")


def start_search(user, raw_filters: dict | None = None) -> tuple[SearchRequest, bool]:
    """Create and queue a search. Returns (search, created).

    Raises ValidationError if the profile is too empty or the filters are invalid."""
    from apps.resumes.services import get_profile

    profile = get_profile(user)
    if not profile_ready(profile):
        raise ValidationError(PROFILE_TOO_EMPTY)
    sources = list(enabled_sources())
    filters = clean_filters(raw_filters or {}, [s.key for s in sources])

    running = (
        SearchRequest.objects.for_user(user)
        .filter(status__in=IN_PROGRESS, created_at__gte=timezone.now() - REUSE_WINDOW)
        .first()
    )
    if running:
        return running, False

    if filters.get("sources"):
        sources = [s for s in sources if s.key in filters["sources"]]
    with transaction.atomic():
        search = SearchRequest.objects.create(
            user=user, profile=profile, profile_snapshot=profile.snapshot(), filters=filters
        )
        SourceRun.objects.bulk_create(SourceRun(search=search, source=s) for s in sources)
        _prune(user)

    from .tasks import run_search

    transaction.on_commit(lambda: run_search.delay(search.pk))
    return search, True


def _prune(user) -> None:
    keep = SearchRequest.objects.for_user(user).values_list("id", flat=True)[:KEEP_SEARCHES]
    SearchRequest.objects.for_user(user).exclude(id__in=list(keep)).delete()


def is_stale(search: SearchRequest) -> bool:
    """Still unfinished long after it started: the worker probably lost it."""
    return search.status in IN_PROGRESS and timezone.now() - search.created_at > STALE_SEARCH_AFTER


# --- execution (runs in the Celery task) ---------------------------------------------------


def execute_search(search_id: int) -> SearchRequest | None:
    search = SearchRequest.objects.filter(pk=search_id).first()
    if search is None or search.status not in IN_PROGRESS:
        return search  # deleted meanwhile, or already handled
    search.status = SearchRequest.Status.RUNNING
    search.started_at = timezone.now()
    search.save(update_fields=["status", "started_at", "updated_at"])
    try:
        for run in search.source_runs.select_related("source"):
            _prepare_source(run)
        results = _store_results(search)
    except Exception as exc:
        logger.exception("Search %s failed", search_id)
        search.status = SearchRequest.Status.FAILED
        search.error = f"Search failed: {exc}"[:1000]
    else:
        failed = search.source_runs.filter(status=SourceRun.Status.FAILED).exists()
        search.status = SearchRequest.Status.PARTIAL if failed else SearchRequest.Status.DONE
        logger.info("Search %s: %s results", search_id, results)
    search.finished_at = timezone.now()
    search.save(update_fields=["status", "error", "finished_at", "updated_at"])
    return search


def _prepare_source(run: SourceRun) -> None:
    """Make sure the source has data: fetch now if empty, refresh in background if stale."""
    from apps.sources.tasks import fetch_source

    source = run.source
    run.status, run.started_at = SourceRun.Status.RUNNING, timezone.now()
    run.save(update_fields=["status", "started_at", "updated_at"])

    stored = Job.objects.searchable().filter(source=source)
    if not stored.exists():
        result = ingest_source(source.key)
        run.from_cache = False
        run.jobs_fetched, run.jobs_new = result.fetched, result.created
        if result.status == "failed":
            run.status, run.error = SourceRun.Status.FAILED, result.reason[:1000]
        elif result.status in ("skipped", "disabled") and not stored.exists():
            run.status, run.error = SourceRun.Status.SKIPPED, result.reason[:1000]
        else:
            run.status = SourceRun.Status.DONE
    else:
        stale_after = timedelta(hours=settings.SEARCH_STALE_AFTER_HOURS)
        if not source.last_success_at or timezone.now() - source.last_success_at > stale_after:
            transaction.on_commit(lambda: fetch_source.delay(source.key))
        run.from_cache = True
        run.jobs_fetched = stored.count()
        run.status = SourceRun.Status.DONE
    run.finished_at = timezone.now()
    run.save()


def _store_results(search: SearchRequest) -> int:
    filters = {**search.filters, "limit": MAX_RESULTS}
    usable = search.source_runs.exclude(status=SourceRun.Status.FAILED)
    filters["sources"] = list(usable.values_list("source__key", flat=True))
    matches = rank_jobs(search.profile_snapshot, filters) if filters["sources"] else []
    with transaction.atomic():
        search.results.all().delete()
        SearchResult.objects.bulk_create(
            SearchResult(
                search=search,
                job=m.job,
                score=m.score,
                score_breakdown=m.breakdown,
                matched_skills=m.matched_skills,
                missing_skills=m.missing_skills,
                rank=rank,
            )
            for rank, m in enumerate(matches, 1)
        )
    return len(matches)


# --- reading results -------------------------------------------------------------------------


def filter_results(search: SearchRequest, params) -> object:
    """Narrow stored results with view-time filters: q, min_score, remote_type."""
    qs = search.results.select_related("job", "job__source").order_by("rank")
    if q := (params.get("q") or "").strip():
        qs = qs.filter(Q(job__title__icontains=q) | Q(job__company_name__icontains=q))
    if (min_score := params.get("min_score")) not in (None, ""):
        with contextlib.suppress(ValueError):
            qs = qs.filter(score__gte=float(min_score))
    if remote_type := params.get("remote_type"):
        qs = qs.filter(job__remote_type=remote_type)
    return qs
