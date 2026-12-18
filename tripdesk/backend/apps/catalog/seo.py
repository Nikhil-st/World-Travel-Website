"""Structured data (JSON-LD) builders. Rich results = higher CTR from Google."""
from __future__ import annotations

import json

from django.conf import settings
from django.utils.html import escape
from django.utils.safestring import mark_safe


def _abs(path: str) -> str:
    return settings.SITE_URL.rstrip("/") + path


def organization() -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "TravelAgency",
        "name": settings.SITE_NAME,
        "url": settings.SITE_URL,
        "telephone": settings.SUPPORT_PHONE,
        "openingHours": "Mo-Su 00:00-23:59",
        "priceRange": "$$",
    }


def breadcrumbs(items: list[tuple[str, str]]) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i, "name": name, "item": _abs(path)}
            for i, (name, path) in enumerate(items, start=1)
        ],
    }


def faq(faqs: list[dict]) -> dict | None:
    if not faqs:
        return None
    return {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": f["q"], "acceptedAnswer": {"@type": "Answer", "text": f["a"]}}
            for f in faqs
        ],
    }


def route_offer(route, low_price: str | None) -> dict | None:
    if not low_price:
        return None
    return {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": f"Flights {route.origin.city} to {route.destination.city}",
        "offers": {"@type": "AggregateOffer", "priceCurrency": "USD", "lowPrice": low_price,
                   "availability": "https://schema.org/InStock"},
    }


def render_jsonld(*blocks) -> str:
    """Serialise safely: `</script>` inside content can't break out of the tag."""
    out = []
    for b in blocks:
        if b:
            payload = json.dumps(b, ensure_ascii=False).replace("</", "<\\/")
            out.append(f'<script type="application/ld+json">{payload}</script>')
    return mark_safe("\n".join(out))  # noqa: S308 - JSON-encoded and "</" escaped above


def meta(title: str, description: str, path: str) -> dict:
    return {"title": escape(title), "description": escape(description), "canonical": _abs(path)}
