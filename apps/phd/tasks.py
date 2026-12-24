from celery import shared_task

from .services import execute_phd_search


@shared_task(soft_time_limit=8 * 60, time_limit=9 * 60)
def run_phd_search(search_id: int) -> str | None:
    search = execute_phd_search(search_id)
    return search.status if search else None
