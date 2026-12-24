from unittest import mock

import pytest
from django.urls import reverse

from apps.core.tasks import ping


@pytest.mark.django_db
def test_health_ok(client):
    response = client.get(reverse("core:health"))
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"database": True, "cache": True}}


@pytest.mark.django_db
def test_health_reports_failing_cache(client):
    with mock.patch("apps.core.views.cache.set", side_effect=ConnectionError("redis down")):
        response = client.get(reverse("core:health"))
    assert response.status_code == 503
    assert response.json()["checks"]["cache"] is False


@pytest.mark.django_db
def test_home_page_anonymous(client):
    response = client.get(reverse("core:home"))
    assert response.status_code == 200
    assert b"Sign up" in response.content


def test_celery_ping_task_runs():
    assert ping.delay().get(timeout=5) == "pong"
