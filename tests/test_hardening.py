import pytest
from django.conf import settings
from django.core.exceptions import ValidationError
from django.test import RequestFactory, override_settings
from django.urls import reverse

from apps.core.ratelimit import client_ip, hit
from tests.factories import ProfileFactory, UserFactory

pytestmark = pytest.mark.django_db


def test_hit_counts_per_window():
    assert all(hit("t", "a", 3, 60) for _ in range(3))
    assert not hit("t", "a", 3, 60)
    assert hit("t", "b", 3, 60)  # other identity has its own budget


def test_client_ip_trusts_forwarded_for_only_when_told():
    request = RequestFactory().get(
        "/", REMOTE_ADDR="10.0.0.1", HTTP_X_FORWARDED_FOR="1.2.3.4, 5.6.7.8"
    )
    assert client_ip(request) == "10.0.0.1"
    with override_settings(TRUST_X_FORWARDED_FOR=True):
        assert client_ip(request) == "1.2.3.4"


def test_login_is_rate_limited_by_ip(client):
    url = reverse("accounts:login")
    for _ in range(10):
        assert (
            client.post(url, {"username": "x@example.com", "password": "nope"}).status_code == 200
        )
    blocked = client.post(url, {"username": "x@example.com", "password": "nope"})
    assert blocked.status_code == 429
    assert b"Too many requests" in blocked.content
    assert client.get(url).status_code == 200  # only POSTs count


def test_signup_is_rate_limited(client):
    url = reverse("accounts:signup")
    for _ in range(5):
        client.post(url, {"email": "bad"})
    assert client.post(url, {"email": "bad"}).status_code == 429


def test_search_start_is_rate_limited_per_user(client, monkeypatch):
    user = UserFactory()
    ProfileFactory(user=user)
    client.force_login(user)
    calls = []

    def fake_start(u, filters):
        calls.append(1)
        raise ValidationError("stop")

    monkeypatch.setattr("apps.searches.services.start_search", fake_start)
    for _ in range(20):
        client.post(reverse("searches:list"), {})
    assert client.post(reverse("searches:list"), {}).status_code == 429
    assert len(calls) == 20
    assert client.get(reverse("searches:list")).status_code == 200


def test_api_token_endpoint_is_throttled(api_client):
    for _ in range(10):
        api_client.post("/api/v1/auth/token/", {"email": "x@example.com", "password": "no"})
    assert (
        api_client.post(
            "/api/v1/auth/token/", {"email": "x@example.com", "password": "no"}
        ).status_code
        == 429
    )


def test_api_search_polling_does_not_use_up_start_budget(api_client, monkeypatch):
    user = UserFactory()
    api_client.force_authenticate(user)
    from rest_framework.throttling import SimpleRateThrottle

    monkeypatch.setitem(SimpleRateThrottle.THROTTLE_RATES, "search", "2/hour")
    for _ in range(5):
        assert api_client.get("/api/v1/searches/").status_code == 200
    statuses = [
        api_client.post("/api/v1/searches/", {}, format="json").status_code for _ in range(3)
    ]
    assert 429 not in statuses[:2] and statuses[2] == 429


def test_cdn_assets_have_integrity_hashes(client):
    html = client.get("/").content.decode()
    assert html.count('integrity="sha384-') == 2


def test_admin_url_comes_from_settings():
    assert reverse("admin:index") == "/" + settings.ADMIN_URL
