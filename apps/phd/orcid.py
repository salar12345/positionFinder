"""ORCID public API: a researcher's email, only when they chose to make it public."""

from __future__ import annotations

from django.core.cache import cache

from apps.sources.base import SourceError
from apps.sources.http import HttpClient

_CACHE_SECONDS = 30 * 24 * 3600


def public_email(orcid_url: str, client: HttpClient | None = None) -> str:
    orcid = (orcid_url or "").rstrip("/").rsplit("/", 1)[-1]
    if not orcid:
        return ""
    key = f"orcid:email:{orcid}"
    cached = cache.get(key)
    if cached is not None:
        return cached
    own = client is None
    client = client or HttpClient(retries=1, backoff=0.5, timeout=(5, 10))
    try:
        data = client.get_json(f"https://pub.orcid.org/v3.0/{orcid}/email")
        emails = [
            e.get("email", "")
            for e in (data.get("email") or [])
            if e.get("visibility") in (None, "public") and e.get("email")
        ]
        email = emails[0] if emails else ""
    except SourceError:
        return ""  # not cached: try again next time
    finally:
        if own:
            client.close()
    cache.set(key, email, _CACHE_SECONDS)
    return email
