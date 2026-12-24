from celery import shared_task

from .services import execute_search


@shared_task(soft_time_limit=14 * 60, time_limit=15 * 60)
def run_search(search_id: int) -> str | None:
    search = execute_search(search_id)
    return search.status if search else None


@shared_task
def send_due_alerts() -> int:
    from .alerts import due_alerts

    ids = list(due_alerts().values_list("id", flat=True))
    for alert_id in ids:
        send_alert.delay(alert_id)
    return len(ids)


@shared_task(soft_time_limit=4 * 60)
def send_alert(alert_id: int) -> int | None:
    from .alerts import run_alert

    return run_alert(alert_id)
