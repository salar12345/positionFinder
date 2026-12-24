"""Normalize stored jobs and refresh dedup links."""

from __future__ import annotations

import logging
import time

from .dedup import run_dedup
from .models import Job
from .normalize import NORMALIZED_FIELDS, NORMALIZER_VERSION, normalize_job

logger = logging.getLogger(__name__)
BATCH_SIZE = 500


def normalize_queryset(queryset) -> int:
    """Normalize the given jobs in batches. Returns how many were processed."""
    done = 0
    ids = list(queryset.values_list("id", flat=True))
    for start in range(0, len(ids), BATCH_SIZE):
        batch = list(Job.objects.filter(id__in=ids[start : start + BATCH_SIZE]))
        for job in batch:
            normalize_job(job)
        Job.objects.bulk_update(batch, NORMALIZED_FIELDS, batch_size=BATCH_SIZE)
        done += len(batch)
    return done


def process_jobs(job_ids=None, *, outdated_only: bool = False) -> dict:
    """Normalize jobs (given ids, or all outdated ones) and then recompute dedup."""
    started = time.monotonic()
    queryset = Job.objects.all()
    if job_ids is not None:
        queryset = queryset.filter(id__in=list(job_ids))
    if outdated_only:
        queryset = queryset.filter(normalized_version__lt=NORMALIZER_VERSION)
    normalized = normalize_queryset(queryset)
    dedup = run_dedup()
    result = {"normalized": normalized, **dedup, "seconds": round(time.monotonic() - started, 1)}
    logger.info("process_jobs: %s", result)
    return result


def cleanup_jobs(now=None) -> dict:
    """Retire expired and long-unseen jobs, delete very old ones, then refresh dedup links."""
    from datetime import timedelta

    from django.conf import settings
    from django.utils import timezone

    now = now or timezone.now()
    active = Job.objects.filter(is_active=True)
    expired = active.filter(expires_at__lte=now).update(is_active=False, updated_at=now)
    unseen = active.filter(
        last_seen_at__lt=now - timedelta(days=settings.JOB_INACTIVE_AFTER_DAYS)
    ).update(is_active=False, updated_at=now)
    deleted, _ = Job.objects.filter(
        last_seen_at__lt=now - timedelta(days=settings.JOB_DELETE_AFTER_DAYS)
    ).delete()
    dedup = run_dedup()
    result = {"expired": expired, "unseen": unseen, "deleted": deleted, **dedup}
    logger.info("cleanup_jobs: %s", result)
    return result
