from decimal import Decimal

from apps.travel.pricing import apply_pricing
from apps.travel.providers.base import FlightOffer, SearchQuery
from apps.travel.providers.mock_gds import MockGDSProvider
from apps.travel.services import _dedupe, get_cached_offer, search_flights


def test_mock_provider_is_deterministic(future):
    q = SearchQuery("JFK", "LHR", future)
    a = [o.offer_id for o in MockGDSProvider().search(q)]
    b = [o.offer_id for o in MockGDSProvider().search(q)]
    assert a == b and len(a) >= 8


def test_most_specific_rule_wins(rules, future):
    offers = MockGDSProvider().search(SearchQuery("JFK", "LHR", future, cabin="BUSINESS", adults=2))
    priced = apply_pricing(offers, passengers=2, rules=sorted(rules, key=lambda r: -r.priority))
    o = priced[0]
    assert o.meta["pricing_rule"] == "biz"
    assert o.service_fee == Decimal("80.00")
    assert o.markup == (o.base_fare * Decimal("0.10")).quantize(Decimal("0.01"))
    assert o.total == o.base_fare + o.taxes + o.markup + o.service_fee


def test_money_is_decimal_not_float(rules, future):
    for o in apply_pricing(MockGDSProvider().search(SearchQuery("JFK", "LHR", future)), 1):
        assert isinstance(o.total, Decimal)
        assert o.total == o.total.quantize(Decimal("0.01"))


def test_search_caches_and_registers_offers(rules, future):
    q = SearchQuery("JFK", "DEL", future)
    first = search_flights(q)
    second = search_flights(q)
    assert first["source"] == "live" and second["source"] == "cache"
    assert first["offers"] == second["offers"]
    assert get_cached_offer(first["offers"][0]["offer_id"]) is not None


def test_results_sorted_by_price(rules, future):
    res = search_flights(SearchQuery("ORD", "CUN", future))
    totals = [Decimal(o["total"]) for o in res["offers"]]
    assert totals == sorted(totals)
    assert res["cheapest"] == str(totals[0])


def test_dedupe_keeps_cheapest(future):
    o = MockGDSProvider().search(SearchQuery("JFK", "LHR", future))[0]
    pricier = FlightOffer.from_dict(o.to_dict())
    pricier.offer_id, pricier.provider, pricier.base_fare = "OTHER", "amadeus", o.base_fare + 50
    assert [x.offer_id for x in _dedupe([pricier, o])] == [o.offer_id]


def test_failing_provider_does_not_break_search(settings, rules, future, monkeypatch):
    from apps.travel.providers import registry

    class Broken(MockGDSProvider):
        name = "broken"

        def search(self, q):
            raise RuntimeError("supplier down")

    monkeypatch.setitem(registry.PROVIDERS, "broken", Broken)
    settings.TRAVEL_PROVIDERS = ["mock_gds", "broken"]
    res = search_flights(SearchQuery("JFK", "LHR", future))
    assert res["count"] > 0
    assert res["errors"][0]["provider"] == "broken"


def test_search_api_validation(api, db, future):
    r = api.get("/api/v1/flights/search/", {"origin": "JFK", "destination": "JFK", "depart_date": future})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "invalid"
    r = api.get("/api/v1/flights/search/", {"origin": "JFK", "destination": "LHR", "depart_date": future,
                                            "adults": 1, "infants": 2})
    assert r.status_code == 400


def test_search_api_ok(api, db, future):
    r = api.get("/api/v1/flights/search/", {"origin": "jfk", "destination": "lhr", "depart_date": future})
    assert r.status_code == 200
    assert r.json()["count"] > 0
