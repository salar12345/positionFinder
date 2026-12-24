import logging

from celery import shared_task
from celery.exceptions import SoftTimeLimitExceeded

from . import services

logger = logging.getLogger(__name__)


@shared_task(soft_time_limit=60, time_limit=75, acks_late=True)
def parse_resume(resume_id: int) -> None:
    """Extract text from a stored resume and merge the result into the user's profile."""
    try:
        services.run_parse(resume_id)
    except SoftTimeLimitExceeded:
        logger.warning("Resume %s took too long to parse", resume_id)
        services.mark_failed(
            resume_id, "Reading your CV took too long. Try a smaller or simpler file."
        )
