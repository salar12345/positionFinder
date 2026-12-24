"""Fetch one source and upsert its jobs. One failing source never affects another."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from apps.jobs.models import Job
from apps.jobs.services import process_jobs

from .base import JobData, SkipItem, SourceError, SourceQuery
from .http import HttpClient
from .models import Source
from .registry import get_adapter

logger = logging.getLogger(__name__)

LOCK_TTL_SECONDS = 30 * 60
BATCH_SIZE = 500

# Field → max length, so one odd item can't break the batch insert.
_MAX_LEN = {
    "title": 300,
    "company_name": 300,
    "location_raw": 300,
    "url": 1000,
    "apply_url": 1000,
    "salary_currency": 3,
    "salary_text": 100,
}
_COPIED_FIELDS = [
    "title", "url", "apply_url", "company_name", "location_raw", "remote_type",
    "employment_type", "salary_min", "salary_max", "salary_currency", "salary_period",
    "salary_text", "tags", "description_html", "posted_at", "expires_at", "raw",
]  # fmt: skip
UPDATE_FIELDS = [*_COPIED_FIELDS, "last_seen_at", "is_active", "updated_at"]


@dataclass
class IngestResult:
    source: str
    status: str = "done"  # done | skipped | disabled | failed
    reason: str = ""
    fetched: int = 0
    created: int = 0
    updated: int = 0
    skipped: int = 0
    closed: int = 0  # jobs gone from a complete listing (company boards)
    duration: float = 0.0
    jobs: list[JobData] = field(default_factory=list, repr=False)  # filled on dry runs


def ingest_source(
    key: str,
    *,
    force: bool = False,
    dry_run: bool = False,
    client: HttpClient | None = None,
    query: SourceQuery | None = None,
    max_items: int | None = None,
) -> IngestResult:
    result = IngestResult(source=key)
    source = Source.objects.get(key=key)
    if not source.enabled and not force:
        result.status, result.reason = "disabled", "source is disabled"
        return result

    adapter = get_adapter(key, source.config)
    if max_items:
        adapter.max_items = max_items
    now = timezone.now()
    if not force and source.last_fetch_at and now - source.last_fetch_at < adapter.min_interval:
        result.status = "skipped"
        result.reason = f"fetched less than {adapter.min_interval} ago"
        return result

    lock = f"sources:ingest-lock:{key}"
    if not cache.add(lock, "1", LOCK_TTL_SECONDS):
        result.status, result.reason = "skipped", "a fetch is already running"
        return result

    started = time.monotonic()
    own_client = client is None
    client = client or HttpClient()
    try:
        if not dry_run:
            Source.objects.filter(pk=source.pk).update(last_fetch_at=now)
        try:
            jobs = _fetch_and_map(adapter, client, query or SourceQuery(), result)
        except SourceError as exc:
            return _fail(source, result, str(exc), dry_run)
        except Exception as exc:  # adapter bug: record it, never crash the caller
            logger.exception("Source %s failed", key)
            return _fail(source, result, f"Unexpected error: {exc}", dry_run)

        if dry_run:
            result.jobs = jobs
            return result
        result.created, result.updated = _upsert(source, jobs, now)
        errors = getattr(adapter, "fetch_errors", None) or []
        if errors:  # some company boards failed, the rest were stored
            result.reason = f"{len(errors)} board(s) failed: " + "; ".join(errors[:3])
        elif getattr(adapter, "complete_listing", False) and result.fetched < adapter.max_items:
            # The source returned every open job: anything we didn't see again is closed.
            result.closed = (
                Job.objects.filter(source=source, is_active=True)
                .exclude(last_seen_at=now)
                .update(is_active=False, updated_at=now)
            )
        # Step 5: derive normalized fields for what we just stored, then regroup duplicates.
        touched = Job.objects.filter(source=source, last_seen_at=now).values_list("id", flat=True)
        process_jobs(touched)
        Source.objects.filter(pk=source.pk).update(last_success_at=timezone.now(), last_error="")
        return result
    finally:
        result.duration = round(time.monotonic() - started, 2)
        cache.delete(lock)
        if own_client:
            client.close()
        logger.info(
            "ingest %s: %s fetched=%s created=%s updated=%s skipped=%s closed=%s in %.1fs %s",
            key, result.status, result.fetched, result.created, result.updated,
            result.skipped, result.closed, result.duration, result.reason,
        )  # fmt: skip


def _fetch_and_map(adapter, client, query, result: IngestResult) -> list[JobData]:
    jobs: dict[str, JobData] = {}
    for item in adapter.fetch(client, query):
        result.fetched += 1
        try:
            data = adapter.map(item)
        except SkipItem:
            result.skipped += 1
            continue
        except Exception:
            logger.warning("Could not map an item from %s", adapter.key, exc_info=True)
            result.skipped += 1
            continue
        jobs.setdefault(data.external_id[:255], data)  # first occurrence wins
    return list(jobs.values())


def _fail(source: Source, result: IngestResult, message: str, dry_run: bool) -> IngestResult:
    result.status, result.reason = "failed", message
    if not dry_run:
        Source.objects.filter(pk=source.pk).update(last_error=message[:2000])
    return result


def _values(data: JobData, now) -> dict:
    values = {name: getattr(data, name) for name in _COPIED_FIELDS}
    for name, limit in _MAX_LEN.items():
        values[name] = (values[name] or "")[:limit]
    values["last_seen_at"] = now
    values["updated_at"] = now
    values["is_active"] = not (data.expires_at and data.expires_at <= now)
    return values


def _upsert(source: Source, jobs: list[JobData], now) -> tuple[int, int]:
    ids = [j.external_id[:255] for j in jobs]
    existing: dict[str, Job] = {}
    for start in range(0, len(ids), BATCH_SIZE):
        chunk = ids[start : start + BATCH_SIZE]
        existing.update(
            (job.external_id, job)
            for job in Job.objects.filter(source=source, external_id__in=chunk)
        )

    to_create, to_update = [], []
    for data in jobs:
        external_id = data.external_id[:255]
        values = _values(data, now)
        job = existing.get(external_id)
        if job is None:
            to_create.append(
                Job(source=source, external_id=external_id, first_seen_at=now, **values)
            )
        else:
            for name, value in values.items():
                setattr(job, name, value)
            to_update.append(job)

    with transaction.atomic():
        Job.objects.bulk_create(to_create, batch_size=BATCH_SIZE)
        Job.objects.bulk_update(to_update, UPDATE_FIELDS, batch_size=BATCH_SIZE)
    return len(to_create), len(to_update)
