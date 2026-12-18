"""
Search orchestration: fan out to every enabled provider in parallel, isolate
failures, normalise, price, de-duplicate, sort and cache.
"""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from concurrent.futures import TimeoutError as FuturesTimeout

from django.conf import settings
from django.core.cache import cache

from .pricing import apply_pricing
from .providers.base import FlightOffer, SearchQuery
from .providers.registry import enabled_providers, get_provider

log = logging.getLogger(__name__)
OFFER_CACHE_PREFIX = "offer:"

SORTS = {
    "price": lambda o: (o.total, o.duration_minutes),
    "duration": lambda o: (o.duration_minutes, o.total),
    "departure": lambda o: (o.segments[0].depart_at, o.total),
}


def _dedupe(offers: list[FlightOffer]) -> list[FlightOffer]:
    """Same flights sold by two suppliers -> keep the cheaper one."""
    best: dict[tuple, FlightOffer] = {}
    for o in offers:
        key = tuple((s.flight_number, s.depart_at) for s in o.segments) + (o.cabin,)
        if key not in best or o.total < best[key].total:
            best[key] = o
    return list(best.values())


def search_flights(query: SearchQuery, sort: str = "price") -> dict:
    cached = cache.get(query.cache_key())
    if cached is not None:
        offers = [FlightOffer.from_dict(d) for d in cached["offers"]]
        source = "cache"
        errors = cached["errors"]
    else:
        started = time.monotonic()
        offers, errors = [], []
        providers = enabled_providers()
        with ThreadPoolExecutor(max_workers=max(len(providers), 1)) as pool:
            futures = {pool.submit(p.search, query): p.name for p in providers}
            try:
                for fut in as_completed(futures, timeout=settings.PROVIDER_TIMEOUT_SECONDS):
                    name = futures[fut]
                    try:
                        offers.extend(fut.result())
                    except Exception as exc:  # one bad supplier must not break search
                        log.warning("provider %s failed: %s", name, exc)
                        errors.append({"provider": name, "error": str(exc)})
            except FuturesTimeout:
                errors.append({"provider": "*", "error": "timeout"})
        offers = _dedupe(apply_pricing(offers, query.passengers))
        log.info("search %s -> %d offers in %.0fms", query.cache_key(), len(offers),
                 (time.monotonic() - started) * 1000)
        cache.set(query.cache_key(), {"offers": [o.to_dict() for o in offers], "errors": errors},
                  settings.SEARCH_CACHE_TTL)
        for o in offers:  # make each offer addressable for quoting/booking
            cache.set(OFFER_CACHE_PREFIX + o.offer_id, o.to_dict(), settings.SEARCH_CACHE_TTL * 6)
        source = "live"

    offers.sort(key=SORTS.get(sort, SORTS["price"]))
    return {
        "source": source,
        "count": len(offers),
        "cheapest": str(offers[0].total) if offers else None,
        "errors": errors,
        "offers": [o.to_dict() for o in offers],
    }


def get_cached_offer(offer_id: str) -> FlightOffer | None:
    data = cache.get(OFFER_CACHE_PREFIX + offer_id)
    return FlightOffer.from_dict(data) if data else None


def reprice_offer(offer: FlightOffer) -> FlightOffer:
    return get_provider(offer.provider).reprice(offer)
