"""Small cache-based rate limiter for the public HTML forms (DRF throttling covers the APIs)."""
from django.conf import settings
from django.core.cache import cache


def client_ip(request) -> str:
    """Real client IP. Behind N trusted proxies (Nginx), read it from X-Forwarded-For;
    otherwise ignore that header, because anyone can forge it."""
    proxies = getattr(settings, "NUM_PROXIES", 0)
    if proxies:
        chain = [p.strip() for p in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if p.strip()]
        if len(chain) >= proxies:
            return chain[-proxies]
    return request.META.get("REMOTE_ADDR", "unknown")


def too_many(request, scope: str, limit: int, window_seconds: int) -> bool:
    """Count this request; True once `limit` is exceeded within the window."""
    key = f"rl:{scope}:{client_ip(request)}"
    added = cache.add(key, 1, window_seconds)
    if added:
        return False
    try:
        count = cache.incr(key)
    except ValueError:  # expired between add and incr
        cache.set(key, 1, window_seconds)
        return False
    return count > limit
