from dataclasses import asdict

from celery import shared_task

from .ingest import ingest_source
from .models import Source


@shared_task(soft_time_limit=14 * 60, time_limit=15 * 60)
def fetch_source(key: str, force: bool = False) -> dict:
    result = asdict(ingest_source(key, force=force))
    result.pop("jobs", None)
    return result


@shared_task
def fetch_all_sources(force: bool = False) -> list[str]:
    """Queue a fetch for every enabled source (each runs and fails independently)."""
    keys = list(Source.objects.filter(enabled=True).values_list("key", flat=True))
    for key in keys:
        fetch_source.delay(key, force=force)
    return keys
