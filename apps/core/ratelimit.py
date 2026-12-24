"""Small cache-based rate limiting for web views (the API uses DRF throttles)."""

from __future__ import annotations

import functools
import time

from django.conf import settings
from django.core.cache import cache
from django.shortcuts import render


def client_ip(request) -> str:
    if getattr(settings, "TRUST_X_FORWARDED_FOR", False):
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "") or "unknown"


def hit(scope: str, ident: str, limit: int, period: int) -> bool:
    """Count one hit; True if still within `limit` per `period` seconds (fixed window)."""
    window = int(time.time() // period)
    key = f"ratelimit:{scope}:{ident}:{window}"
    if cache.add(key, 1, period + 1):
        return True
    try:
        return cache.incr(key) <= limit
    except ValueError:  # expired between add and incr
        cache.add(key, 1, period + 1)
        return True


def rate_limit(scope: str, limit: int, period: int, *, by: str = "user", methods=("POST",)):
    """Limit a view to `limit` requests per `period` seconds, keyed by user (or IP when
    anonymous) or always by IP (`by="ip"`). Over the limit: a 429 page."""

    def decorator(view):
        @functools.wraps(view)
        def wrapped(request, *args, **kwargs):
            if request.method in methods:
                if by == "user" and request.user.is_authenticated:
                    ident = f"u{request.user.pk}"
                else:
                    ident = f"ip{client_ip(request)}"
                if not hit(scope, ident, limit, period):
                    return render(request, "core/429.html", {"period": period}, status=429)
            return view(request, *args, **kwargs)

        return wrapped

    return decorator
