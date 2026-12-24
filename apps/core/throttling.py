from rest_framework.throttling import ScopedRateThrottle


class WriteScopedRateThrottle(ScopedRateThrottle):
    """Like ScopedRateThrottle, but only POST/PUT/PATCH/DELETE count: polling a search's
    status must not use up the "start a search" allowance."""

    def allow_request(self, request, view):
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return True
        return super().allow_request(request, view)
