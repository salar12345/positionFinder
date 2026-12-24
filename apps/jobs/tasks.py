from celery import shared_task

from .services import cleanup_jobs as _cleanup_jobs


@shared_task
def cleanup_jobs() -> dict:
    return _cleanup_jobs()
