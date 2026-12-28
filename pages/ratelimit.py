import time

from django.conf import settings
from django.core.cache import cache
from django.shortcuts import render


def over_limit(scope, ip, limit, seconds):
    """Count one hit in a fixed window; True when this hit is above `limit`."""
    key = f"rl:{scope}:{ip}:{int(time.time() // seconds)}"
    cache.add(key, 0, seconds)
    try:
        count = cache.incr(key)
    except ValueError:  # the key expired between add and incr
        cache.add(key, 1, seconds)
        count = 1
    return count > limit


class RateLimitMiddleware:
    """Limits POSTs per client IP before any later middleware (CSRF) reads the body."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == "POST":
            rule = settings.RATE_LIMITS.get(request.path_info)
            if rule:
                scope, limit, seconds = rule
                # shortcut: REMOTE_ADDR only; behind a reverse proxy all visitors share the
                # proxy's IP and one limit. Phase 3.3 must read the real client IP (trusted
                # proxy header) and use a shared cache before go-live.
                ip = request.META.get("REMOTE_ADDR", "")
                if over_limit(scope, ip, limit, seconds):
                    response = render(request, "429.html", status=429)
                    response["Retry-After"] = str(seconds - int(time.time()) % seconds)
                    return response
        return self.get_response(request)
