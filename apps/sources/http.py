"""Shared HTTP client for job sources: timeouts, retries with backoff, size cap, JSON only."""

from __future__ import annotations

import json

import requests
from django.conf import settings
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .base import SourceError

MAX_RESPONSE_BYTES = 20 * 1024 * 1024


def user_agent() -> str:
    contact = settings.SOURCES_CONTACT_URL
    return f"positionFinder/0.1 (+{contact})" if contact else "positionFinder/0.1"


class HttpClient:
    def __init__(self, retries: int = 3, backoff: float = 1.0, timeout=(10, 30)):
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": user_agent(), "Accept": "application/json"})
        retry = Retry(
            total=retries,
            backoff_factor=backoff,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=("GET",),
            respect_retry_after_header=True,
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)

    def get_json(self, url: str, params: dict | None = None):
        try:
            response = self.session.get(url, params=params, timeout=self.timeout, stream=True)
        except requests.RequestException as exc:
            raise SourceError(f"Request to {url} failed: {exc}") from exc
        with response:
            if response.status_code >= 400:
                raise SourceError(f"{url} returned HTTP {response.status_code}")
            body = bytearray()
            for chunk in response.iter_content(64 * 1024):
                body.extend(chunk)
                if len(body) > MAX_RESPONSE_BYTES:
                    raise SourceError(f"{url} response is larger than {MAX_RESPONSE_BYTES} bytes")
        try:
            return json.loads(body)
        except ValueError as exc:
            raise SourceError(f"{url} did not return valid JSON") from exc

    def close(self):
        self.session.close()
