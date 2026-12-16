"""Limit how often one IP address can submit a form (e.g. sign-ups)."""
from functools import wraps

from django.core.cache import cache
from django.shortcuts import render


def rate_limit(name, limit, period_seconds):
    """Allow at most `limit` POST requests per IP address every `period_seconds`."""

    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if request.method == "POST":
                key = f"ratelimit:{name}:{request.META.get('REMOTE_ADDR', 'unknown')}"
                cache.add(key, 0, timeout=period_seconds)
                try:
                    count = cache.incr(key)
                except ValueError:  # the counter expired between the two lines above
                    cache.set(key, 1, timeout=period_seconds)
                    count = 1
                if count > limit:
                    return render(request, "429.html", status=429)
            return view_func(request, *args, **kwargs)

        return wrapper

    return decorator
