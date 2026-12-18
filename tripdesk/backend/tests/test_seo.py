import json
import re


def _jsonld(html: str):
    return [json.loads(m) for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]


def test_route_page_is_seo_complete(client, route, rules):
    r = client.get("/flights/new-york-to-london/")
    html = r.content.decode()
    assert r.status_code == 200
    assert "<title>Cheap Flights New York to London (JFK-LHR)</title>" in html
    assert 'rel="canonical" href="http://testserver/flights/new-york-to-london/"' in html
    assert '<meta name="description"' in html
    assert html.count("<h1>") == 1
    types = {b["@type"] for b in _jsonld(html)}
    assert {"TravelAgency", "BreadcrumbList", "FAQPage", "Product"} <= types
    assert "not an airline" in html  # compliance disclosure on every page


def test_meta_title_within_google_limit(route):
    assert len(route.meta_title) <= 60 and len(route.meta_description) <= 160


def test_sitemap_and_robots(client, route):
    sm = client.get("/sitemap.xml").content.decode()
    assert "/flights/new-york-to-london/" in sm and "<lastmod>" in sm
    robots = client.get("/robots.txt").content.decode()
    assert "Disallow: /pay/" in robots and "Sitemap:" in robots


def test_jsonld_cannot_break_out_of_script(db):
    from apps.catalog.seo import faq, render_jsonld

    out = render_jsonld(faq([{"q": "</script><script>alert(1)</script>", "a": "x"}]))
    assert "</script><script>" not in out


def test_unpublished_route_404(client, route):
    route.published = False
    route.save()
    from django.core.cache import cache

    cache.clear()
    assert client.get("/flights/new-york-to-london/").status_code == 404


def test_security_headers(client, db):
    r = client.get("/robots.txt")
    assert r["X-Frame-Options"] == "DENY"
    assert r["X-Content-Type-Options"] == "nosniff"
    assert "Referrer-Policy" in r
