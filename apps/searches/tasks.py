from celery import shared_task

from .services import execute_search


@shared_task(soft_time_limit=14 * 60, time_limit=15 * 60)
def run_search(search_id: int) -> str | None:
    search = execute_search(search_id)
    return search.status if search else None
