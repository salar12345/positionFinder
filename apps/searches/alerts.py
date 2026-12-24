"""Email alerts: saved filters that send new matching jobs daily or weekly."""

from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from apps.matching.ranking import rank_jobs

from .models import Alert
from .services import clean_filters, enabled_sources, profile_ready

logger = logging.getLogger(__name__)

MAX_ALERTS_PER_USER = 5
MAX_JOBS_PER_EMAIL = 10
DUE_AFTER = {
    Alert.Frequency.DAILY: timedelta(hours=23),  # an hour of slack so it doesn't drift
    Alert.Frequency.WEEKLY: timedelta(days=7) - timedelta(hours=1),
}
_SALT = "alert-unsubscribe"


def create_alert(user, filters: dict, frequency: str = Alert.Frequency.DAILY, name: str = ""):
    if Alert.objects.for_user(user).count() >= MAX_ALERTS_PER_USER:
        raise ValidationError(f"You can have at most {MAX_ALERTS_PER_USER} alerts.")
    filters = clean_filters(filters, [s.key for s in enabled_sources()])
    return Alert.objects.create(user=user, filters=filters, frequency=frequency, name=name[:100])


def due_alerts(now=None):
    now = now or timezone.now()
    due = Q(last_run_at__isnull=True)
    for frequency, after in DUE_AFTER.items():
        due |= Q(frequency=frequency, last_run_at__lte=now - after)
    return Alert.objects.filter(due, is_active=True, user__is_active=True)


def run_alert(alert_id: int, now=None) -> int | None:
    """Rank jobs that are new since the last run and email the best. Returns jobs sent,
    or None if the alert wasn't due (or is being handled by another worker)."""
    from apps.resumes.services import get_profile

    now = now or timezone.now()
    with transaction.atomic():
        alert = due_alerts(now).select_for_update(skip_locked=True).filter(pk=alert_id).first()
        if alert is None:
            return None
        since = alert.last_run_at or alert.created_at
        alert.last_run_at = now
        profile = get_profile(alert.user)
        matches = []
        if profile_ready(profile):
            filters = {**alert.filters, "first_seen_after": since, "limit": MAX_JOBS_PER_EMAIL}
            matches = rank_jobs(profile.snapshot(), filters)
        if matches:
            _send(alert, matches)
            alert.last_sent_at, alert.last_sent_count = now, len(matches)
        alert.save(update_fields=["last_run_at", "last_sent_at", "last_sent_count", "updated_at"])
    logger.info("Alert %s: %s new matches", alert_id, len(matches))
    return len(matches)


def _send(alert: Alert, matches) -> None:
    context = {
        "alert": alert,
        "matches": matches,
        "site_url": settings.SITE_URL,
        "manage_url": settings.SITE_URL + reverse("searches:list"),
        "unsubscribe_url": settings.SITE_URL
        + reverse("searches:alert_unsubscribe", args=[unsubscribe_token(alert)]),
    }
    count = len(matches)
    send_mail(
        subject=f"{count} new job{'s' if count != 1 else ''} matching your profile",
        message=render_to_string("searches/email/alert.txt", context),
        html_message=render_to_string("searches/email/alert.html", context),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[alert.user.email],
    )


def unsubscribe_token(alert: Alert) -> str:
    return signing.dumps({"alert": alert.pk}, salt=_SALT)


def alert_from_token(token: str) -> Alert | None:
    try:
        data = signing.loads(token, salt=_SALT)
    except signing.BadSignature:
        return None
    return Alert.objects.filter(pk=data.get("alert")).first()
