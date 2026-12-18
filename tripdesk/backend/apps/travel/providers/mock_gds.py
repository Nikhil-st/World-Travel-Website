"""
Deterministic mock GDS.

Produces realistic, *repeatable* offers for any IATA pair (same query -> same
results), so demos, tests and frontend work never depend on a paid sandbox.
"""
from __future__ import annotations

import hashlib
import math
import random
import string
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from .base import FlightOffer, FlightProvider, SearchQuery, Segment, TicketResult

CARRIERS = [
    ("AA", "American Airlines"), ("DL", "Delta Air Lines"), ("UA", "United Airlines"),
    ("BA", "British Airways"), ("EK", "Emirates"), ("LH", "Lufthansa"),
    ("AI", "Air India"), ("QR", "Qatar Airways"), ("B6", "JetBlue"), ("AS", "Alaska Airlines"),
]
HUBS = ["JFK", "ORD", "ATL", "DFW", "MIA", "IAH", "LHR", "DXB", "FRA", "DOH", "DEL", "BOM", "SIN", "IST"]
# lat, lon — used for great-circle block times so mock itineraries look real
COORDS = {
    "JFK": (40.64, -73.78), "LAX": (33.94, -118.41), "ORD": (41.98, -87.90), "MIA": (25.79, -80.29),
    "SFO": (37.62, -122.38), "DFW": (32.90, -97.04), "ATL": (33.64, -84.43), "LHR": (51.47, -0.45),
    "CDG": (49.01, 2.55), "FRA": (50.04, 8.56), "DXB": (25.25, 55.36), "DOH": (25.27, 51.61),
    "DEL": (28.56, 77.10), "CUN": (21.04, -86.87), "GEO": (6.50, -58.25), "HNL": (21.32, -157.92),
    "FCO": (41.80, 12.25), "BOM": (19.09, 72.87), "YYZ": (43.68, -79.63), "SEA": (47.45, -122.31),
    "POS": (10.60, -61.34), "KIN": (17.94, -76.79), "MBJ": (18.50, -77.91), "SJU": (18.44, -66.00),
    "PUJ": (18.57, -68.36), "BOS": (42.36, -71.01), "IAD": (38.95, -77.46), "IAH": (29.98, -95.34),
    "LAS": (36.08, -115.15), "MCO": (28.43, -81.31), "DEN": (39.86, -104.67), "EWR": (40.69, -74.17),
    "BLR": (13.20, 77.71), "MAA": (12.99, 80.17), "HYD": (17.24, 78.43), "CCU": (22.65, 88.45),
    "GOI": (15.38, 73.83), "JAI": (26.82, 75.81), "COK": (10.15, 76.40), "TRV": (8.48, 76.92),
    "SXR": (33.99, 74.77), "IXL": (34.14, 77.55), "DPS": (-8.75, 115.17), "SIN": (1.36, 103.99),
    "BKK": (13.69, 100.75), "MLE": (4.19, 73.53), "HND": (35.55, 139.78), "SYD": (-33.95, 151.18),
    "JTR": (36.40, 25.48), "ZRH": (47.46, 8.55), "CPT": (-33.97, 18.60), "AMS": (52.31, 4.76),
    "MAD": (40.49, -3.57), "IST": (41.28, 28.75), "MEX": (19.44, -99.07), "AUH": (24.43, 54.65),
}
CABIN_MULTIPLIER = {"ECONOMY": 1.0, "PREMIUM_ECONOMY": 1.7, "BUSINESS": 3.6, "FIRST": 6.0}
CENT = Decimal("0.01")


def block_minutes(a: str, b: str) -> int:
    """Gate-to-gate time: great-circle distance at ~830 km/h + 35 min taxi/climb."""
    if a in COORDS and b in COORDS:
        (la1, lo1), (la2, lo2) = (map(math.radians, COORDS[a]), map(math.radians, COORDS[b]))
        km = 2 * 6371 * math.asin(math.sqrt(math.sin((la2 - la1) / 2) ** 2
                                            + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2))
        return int(km / 830 * 60) + 35
    return 90 + (_seed(*sorted((a, b))) % 600)


def _seed(*parts) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12], 16)


class MockGDSProvider(FlightProvider):
    name = "mock_gds"

    def search(self, query: SearchQuery) -> list[FlightOffer]:
        rng = random.Random(_seed(query.origin, query.destination, query.depart_date, query.cabin))
        route_base = 60 + block_minutes(query.origin, query.destination) * 0.9
        paying_pax = query.adults + query.children
        offers = []
        for i in range(rng.randint(8, 14)):
            code, name = rng.choice(CARRIERS)
            stops = 0 if query.nonstop_only else rng.choices([0, 1, 2], weights=[5, 4, 1])[0]
            dep = datetime.combine(query.depart_date, datetime.min.time(), tzinfo=timezone.utc) + timedelta(
                hours=rng.randint(5, 22), minutes=rng.choice([0, 15, 30, 45])
            )
            segments, cursor, here = [], dep, query.origin
            direct = block_minutes(query.origin, query.destination)
            # only connect through hubs that don't make a huge detour (no NYC->Doha->Trinidad)
            hubs = [h for h in HUBS if h not in (query.origin, query.destination)
                    and block_minutes(query.origin, h) + block_minutes(h, query.destination) < direct * 1.45 + 120]
            stops = min(stops, len(hubs))
            path = rng.sample(hubs, stops) + [query.destination]
            for nxt in path:
                dur = timedelta(minutes=int(block_minutes(here, nxt) * rng.uniform(0.97, 1.05)) // 5 * 5)
                segments.append(Segment(code, f"{code}{rng.randint(100, 9999)}", here, nxt, cursor, cursor + dur))
                cursor = cursor + dur + timedelta(minutes=rng.randint(55, 180))
                here = nxt
            per_pax = route_base * CABIN_MULTIPLIER.get(query.cabin, 1.0) * (1.15 - 0.12 * stops)
            per_pax *= rng.uniform(0.85, 1.35)
            base = (Decimal(per_pax) * paying_pax + Decimal(35) * query.infants).quantize(CENT, ROUND_HALF_UP)
            taxes = (base * Decimal("0.14") + Decimal("5.60") * len(segments)).quantize(CENT, ROUND_HALF_UP)
            offers.append(
                FlightOffer(
                    offer_id=f"MOCK-{_seed(query.cache_key(), i) % 10**10:010d}",
                    provider=self.name, carrier=code, carrier_name=name, segments=segments,
                    cabin=query.cabin, base_fare=base, taxes=taxes, currency=query.currency,
                    seats_left=rng.randint(1, 9), refundable=rng.random() < 0.3,
                    baggage=rng.choice(["1 carry-on", "1 checked bag", "2 checked bags"]),
                )
            )
        return offers

    def reprice(self, offer: FlightOffer) -> FlightOffer:
        return offer  # mock fares never move

    def issue_ticket(self, offer: FlightOffer, passengers: list[dict]) -> TicketResult:
        rng = random.Random(_seed(offer.offer_id, len(passengers)))
        pnr = "".join(rng.choices(string.ascii_uppercase + string.digits, k=6))
        tickets = [f"{rng.randint(100, 999)}-{rng.randint(10**9, 10**10 - 1)}" for _ in passengers]
        return TicketResult(success=True, pnr=pnr, ticket_numbers=tickets)
