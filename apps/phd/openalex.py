"""OpenAlex (https://openalex.org, CC0 data) client: cached, optional API key, no personal data.

Without a key OpenAlex shares a small daily budget per IP, so every response is cached
(7 days) and stored universities/professors are reused across searches.
"""

from __future__ import annotations

import hashlib
import json

from django.conf import settings
from django.core.cache import cache

from apps.sources.base import SourceError
from apps.sources.http import HttpClient

BASE_URL = "https://api.openalex.org/"
CACHE_SECONDS = 7 * 24 * 3600
MAX_OR_VALUES = 50  # OpenAlex allows up to 100 values in one OR filter; stay well under


class OpenAlexError(SourceError):
    pass


class OpenAlex:
    def __init__(self, client: HttpClient | None = None):
        self.client = client or HttpClient(retries=2, backoff=1.0)
        self.calls = 0  # real HTTP calls made (cache misses)

    def get(self, path: str, **params) -> dict:
        params = {k: v for k, v in params.items() if v not in (None, "")}
        key = (
            "openalex:"
            + hashlib.sha256((path + json.dumps(params, sort_keys=True)).encode()).hexdigest()
        )
        cached = cache.get(key)
        if cached is not None:
            return cached
        if settings.OPENALEX_API_KEY:
            params["api_key"] = settings.OPENALEX_API_KEY  # not part of the cache key
        try:
            data = self.client.get_json(BASE_URL + path, params=params)
        except SourceError as exc:
            raise OpenAlexError(str(exc).replace(settings.OPENALEX_API_KEY or "\0", "***")) from exc
        self.calls += 1
        if not isinstance(data, dict):
            raise OpenAlexError(f"Unexpected OpenAlex response for {path}")
        cache.set(key, data, CACHE_SECONDS)
        return data

    def group(self, path: str, filter: str, group_by: str) -> list[dict]:
        return self.get(path, filter=filter, group_by=group_by).get("group_by") or []

    def list(self, path: str, filter: str, select: str, per_page: int = 200, pages: int = 1,
             sort: str | None = None) -> list[dict]:  # fmt: skip
        out: list[dict] = []
        for page in range(1, pages + 1):
            data = self.get(
                path, filter=filter, select=select, per_page=per_page, page=page, sort=sort
            )
            results = data.get("results") or []
            out.extend(results)
            if len(results) < per_page:
                break
        return out

    def by_ids(self, path: str, ids: list[str], select: str) -> list[dict]:
        """Fetch entities by OpenAlex id, MAX_OR_VALUES per call."""
        out: list[dict] = []
        for start in range(0, len(ids), MAX_OR_VALUES):
            chunk = ids[start : start + MAX_OR_VALUES]
            out.extend(self.list(path, f"openalex:{'|'.join(chunk)}", select, per_page=len(chunk)))
        return out

    def close(self):
        self.client.close()


def short_id(value: str | None) -> str:
    """'https://openalex.org/I62916508' → 'I62916508'."""
    return (value or "").rstrip("/").rsplit("/", 1)[-1]


# --- small cached lookups for the search form ---------------------------------------------


def countries(api: OpenAlex | None = None) -> list[tuple[str, str]]:
    """(ISO code, name) of countries that have universities, sorted by name."""
    api = api or OpenAlex()
    groups = api.group("institutions", "type:education", "country_code")
    pairs = [(short_id(g["key"]).upper(), g["key_display_name"]) for g in groups if g.get("key")]
    return sorted(pairs, key=lambda p: p[1])


def regions(country_code: str, api: OpenAlex | None = None) -> list[str]:
    """Provinces/states with universities in a country (OpenAlex geo.region)."""
    api = api or OpenAlex()
    groups = api.group(
        "institutions", f"type:education,country_code:{country_code.lower()}", "geo.region"
    )
    names = [g["key_display_name"] for g in groups if g.get("key") and g["key"] != "unknown"]
    return sorted(set(names))
