"""Rank searchable jobs for a profile: DB filters → TF-IDF → scores → sorted matches."""

from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.db.models import Q
from django.db.models.functions import Substr
from django.utils import timezone

from apps.core.choices import RemoteType
from apps.jobs.models import Job

from .profile import MatchProfile
from .scoring import Match, eligibility, remote_ok, score_job
from .text import TfidfScorer

DEFAULT_MIN_SCORE = 20
DEFAULT_LIMIT = 200
JOB_TEXT_CHARS = 4000
_FIELDS = (
    "id",
    "source_id",
    "title",
    "title_canonical",
    "company_name",
    "skills",
    "seniority",
    "regions",
    "remote_type",
    "posted_at",
    "first_seen_at",
    "fingerprint",
)


def candidate_jobs(filters: dict | None = None):
    """Searchable jobs after the cheap, DB-side filters (newest first, capped)."""
    filters = filters or {}
    qs = Job.objects.searchable()
    if days := filters.get("posted_within_days"):
        since = timezone.now() - timedelta(days=int(days))
        qs = qs.filter(
            Q(posted_at__gte=since) | Q(posted_at__isnull=True, first_seen_at__gte=since)
        )
    if new_since := filters.get("first_seen_after"):  # email alerts: only jobs new since then
        qs = qs.filter(first_seen_at__gt=new_since)
    if sources := filters.get("sources"):
        qs = qs.filter(source__key__in=list(sources))
    if filters.get("remote_only"):
        qs = qs.exclude(remote_type__in=[RemoteType.HYBRID, RemoteType.ONSITE])
    limit = getattr(settings, "MATCH_MAX_CANDIDATES", 20000)
    return (
        qs.select_related("source")
        .only(*_FIELDS, "source__key", "source__name")
        .annotate(description_head=Substr("description", 1, JOB_TEXT_CHARS))  # not 30k each
        .order_by("-posted_at", "-id")[:limit]
    )


def job_text(job) -> str:
    skills = " ".join(job.skills or [])
    head = getattr(job, "description_head", None)
    if head is None:
        head = (job.description or "")[:JOB_TEXT_CHARS]
    return "\n".join([job.title] * 3 + [skills] * 2 + [head])


def rank_jobs(snapshot: dict, filters: dict | None = None, jobs=None) -> list[Match]:
    """Score `jobs` (default: candidate_jobs(filters)) for the profile snapshot.

    Returns matches with score ≥ min_score, best first, at most `limit`."""
    filters = filters or {}
    profile = MatchProfile.from_snapshot(snapshot)
    if profile.is_empty:
        return []
    jobs = list(candidate_jobs(filters) if jobs is None else jobs)
    jobs = [j for j in jobs if remote_ok(profile, j) and eligibility(profile, j) is not False]
    if not jobs:
        return []

    query = profile.text
    cosines = TfidfScorer([job_text(j) for j in jobs]).similarities(query) if query else None
    matches = [score_job(profile, j, cosines[i] if cosines else None) for i, j in enumerate(jobs)]

    min_score = float(filters.get("min_score", DEFAULT_MIN_SCORE))
    matches = [m for m in matches if m.score >= min_score]
    far_past = timezone.now() - timedelta(days=36500)
    matches.sort(
        key=lambda m: (m.score, m.job.posted_at or m.job.first_seen_at or far_past),
        reverse=True,
    )
    return _one_per_fingerprint(matches)[: int(filters.get("limit", DEFAULT_LIMIT))]


def _one_per_fingerprint(matches: list[Match]) -> list[Match]:
    """A company can post the same title twice on one board (dedup keeps both, Step 5);
    in one result list, show only the best-ranked copy."""
    seen: set[str] = set()
    out = []
    for m in matches:
        key = getattr(m.job, "fingerprint", "")
        if key and key in seen:
            continue
        seen.add(key)
        out.append(m)
    return out
