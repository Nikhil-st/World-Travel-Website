from datetime import date, timedelta

from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import cache_page
from django.views.decorators.http import require_GET

from apps.travel.providers.base import SearchQuery
from apps.travel.services import search_flights

from . import seo
from .models import Destination, RouteLanding


@cache_page(60 * 30)
def route(request, slug):
    r = get_object_or_404(RouteLanding.objects.select_related("origin", "destination"), slug=slug, published=True)
    # Indicative fare from a ~3-week-out search (cached) — fresh content + price in snippets.
    sample = search_flights(SearchQuery(r.origin_id, r.destination_id, date.today() + timedelta(days=21)))
    crumbs = [("Home", "/"), ("Flights", "/#flights"), (f"{r.origin.city} to {r.destination.city}", r.get_absolute_url())]
    return render(request, "catalog/route.html", {
        "r": r, "cheapest": sample["cheapest"], "offers": sample["offers"][:5],
        "meta": seo.meta(r.meta_title, r.meta_description, r.get_absolute_url()),
        "jsonld": seo.render_jsonld(seo.organization(), seo.breadcrumbs(crumbs), seo.faq(r.faqs),
                                    seo.route_offer(r, sample["cheapest"])),
        "crumbs": crumbs,
    })


@cache_page(60 * 30)
def destination(request, slug):
    d = get_object_or_404(Destination.objects.select_related("airport"), slug=slug, published=True)
    crumbs = [("Home", "/"), ("Guides", "/destinations/"), (d.airport.city, d.get_absolute_url())]
    routes = RouteLanding.objects.filter(destination=d.airport, published=True).select_related("origin")
    return render(request, "catalog/destination.html", {
        "d": d, "routes": routes, "crumbs": crumbs,
        "meta": seo.meta(d.meta_title, d.meta_description, d.get_absolute_url()),
        "jsonld": seo.render_jsonld(seo.organization(), seo.breadcrumbs(crumbs), seo.faq(d.faqs)),
    })


@require_GET
def robots_txt(request):
    lines = [
        "User-agent: *",
        "Disallow: /admin/",
        "Disallow: /api/",
        "Disallow: /pay/",  # private payment pages must never be indexed
        "Disallow: /book/confirmation/",
        "Disallow: /manage/",
        f"Sitemap: {settings.SITE_URL.rstrip('/')}/sitemap.xml",
    ]
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain")
