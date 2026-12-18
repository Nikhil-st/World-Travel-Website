"""
Amadeus Self-Service adapter (Flight Offers Search v2).

Shows the production integration shape: OAuth2 client-credentials with the
token cached until shortly before expiry, timeouts on every call, and mapping
the supplier payload into our normalized FlightOffer. Enabled with
TRAVEL_PROVIDERS=mock_gds,amadeus plus AMADEUS_CLIENT_ID/SECRET.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache

from .base import FlightOffer, FlightProvider, ProviderError, SearchQuery, Segment, TicketResult

TOKEN_CACHE_KEY = "amadeus:token"  # noqa: S105 - cache key name, not a secret


class AmadeusProvider(FlightProvider):
    name = "amadeus"

    def __init__(self, session=None):
        import requests  # imported lazily so the mock-only setup has no extra dependency

        self.http = session or requests.Session()
        self.base = settings.AMADEUS_BASE_URL.rstrip("/")
        self.timeout = settings.PROVIDER_TIMEOUT_SECONDS

    # -- auth -----------------------------------------------------------------
    def _token(self) -> str:
        token = cache.get(TOKEN_CACHE_KEY)
        if token:
            return token
        if not (settings.AMADEUS_CLIENT_ID and settings.AMADEUS_CLIENT_SECRET):
            raise ProviderError("Amadeus credentials are not configured")
        r = self.http.post(
            f"{self.base}/v1/security/oauth2/token",
            data={
                "grant_type": "client_credentials",
                "client_id": settings.AMADEUS_CLIENT_ID,
                "client_secret": settings.AMADEUS_CLIENT_SECRET,
            },
            timeout=self.timeout,
        )
        if r.status_code != 200:
            raise ProviderError(f"Amadeus auth failed: HTTP {r.status_code}")
        body = r.json()
        cache.set(TOKEN_CACHE_KEY, body["access_token"], timeout=max(body.get("expires_in", 1799) - 60, 60))
        return body["access_token"]

    def _get(self, path, params):
        r = self.http.get(
            f"{self.base}{path}", params=params,
            headers={"Authorization": f"Bearer {self._token()}"}, timeout=self.timeout,
        )
        if r.status_code == 401:
            cache.delete(TOKEN_CACHE_KEY)
        if r.status_code >= 400:
            raise ProviderError(f"Amadeus {path} failed: HTTP {r.status_code}")
        return r.json()

    # -- API ------------------------------------------------------------------
    def search(self, query: SearchQuery) -> list[FlightOffer]:
        params = {
            "originLocationCode": query.origin,
            "destinationLocationCode": query.destination,
            "departureDate": query.depart_date.isoformat(),
            "adults": query.adults,
            "children": query.children,
            "infants": query.infants,
            "travelClass": query.cabin,
            "nonStop": str(query.nonstop_only).lower(),
            "currencyCode": query.currency,
            "max": 50,
        }
        if query.return_date:
            params["returnDate"] = query.return_date.isoformat()
        payload = self._get("/v2/shopping/flight-offers", params)
        carriers = payload.get("dictionaries", {}).get("carriers", {})
        return [self._map(o, carriers, query) for o in payload.get("data", [])]

    def _map(self, o, carriers, query) -> FlightOffer:
        itin = o["itineraries"][0]
        segs = [
            Segment(
                carrier=s["carrierCode"], flight_number=f'{s["carrierCode"]}{s["number"]}',
                origin=s["departure"]["iataCode"], destination=s["arrival"]["iataCode"],
                depart_at=datetime.fromisoformat(s["departure"]["at"]),
                arrive_at=datetime.fromisoformat(s["arrival"]["at"]),
            )
            for s in itin["segments"]
        ]
        price = o["price"]
        base = Decimal(price["base"])
        code = o.get("validatingAirlineCodes", [segs[0].carrier])[0]
        return FlightOffer(
            offer_id=f'AMA-{o["id"]}', provider=self.name, carrier=code,
            carrier_name=carriers.get(code, code), segments=segs, cabin=query.cabin,
            base_fare=base, taxes=Decimal(price["grandTotal"]) - base, currency=price["currency"],
            seats_left=o.get("numberOfBookableSeats", 1), meta={"raw": o},
        )

    def reprice(self, offer: FlightOffer) -> FlightOffer:
        # Production: POST /v1/shopping/flight-offers/pricing with offer.meta["raw"]
        return offer

    def issue_ticket(self, offer: FlightOffer, passengers: list[dict]) -> TicketResult:
        # Production: POST /v1/booking/flight-orders, then ticketing via the consolidator/BSP.
        return TicketResult(success=False, error="Ticketing is handled by the consolidator queue")
