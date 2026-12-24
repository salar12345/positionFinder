import pytest
import requests
import responses
from django.test import override_settings
from responses.registries import OrderedRegistry

from apps.sources import http
from apps.sources.base import SourceError
from apps.sources.http import HttpClient

URL = "https://api.example.com/jobs"


@responses.activate(registry=OrderedRegistry)
def test_retries_on_server_errors_then_succeeds():
    responses.add(responses.GET, URL, status=503)
    responses.add(responses.GET, URL, status=429)
    responses.add(responses.GET, URL, json={"ok": True})
    assert HttpClient(retries=3, backoff=0).get_json(URL) == {"ok": True}
    assert len(responses.calls) == 3


@responses.activate(registry=OrderedRegistry)
def test_gives_up_after_retries():
    for _ in range(3):
        responses.add(responses.GET, URL, status=502)
    with pytest.raises(SourceError, match="HTTP 502"):
        HttpClient(retries=2, backoff=0).get_json(URL)


@responses.activate
def test_client_errors_are_not_retried():
    responses.add(responses.GET, URL, status=404)
    with pytest.raises(SourceError, match="HTTP 404"):
        HttpClient(retries=3, backoff=0).get_json(URL)
    assert len(responses.calls) == 1


@responses.activate
def test_invalid_json():
    responses.add(responses.GET, URL, body="<html>")
    with pytest.raises(SourceError, match="valid JSON"):
        HttpClient(retries=0).get_json(URL)


@responses.activate
def test_size_cap(monkeypatch):
    monkeypatch.setattr(http, "MAX_RESPONSE_BYTES", 100)
    responses.add(responses.GET, URL, body="x" * 1000)
    with pytest.raises(SourceError, match="larger than"):
        HttpClient(retries=0).get_json(URL)


@responses.activate
def test_network_error():
    responses.add(responses.GET, URL, body=requests.ConnectionError("boom"))
    with pytest.raises(SourceError, match="failed"):
        HttpClient(retries=0).get_json(URL)


@responses.activate
def test_user_agent_is_generic_and_sends_no_personal_data():
    responses.add(responses.GET, URL, json={})
    HttpClient(retries=0).get_json(URL)
    assert responses.calls[0].request.headers["User-Agent"] == "positionFinder/0.1"


@override_settings(SOURCES_CONTACT_URL="https://example.org/bot")
def test_user_agent_with_contact_url():
    assert http.user_agent() == "positionFinder/0.1 (+https://example.org/bot)"
