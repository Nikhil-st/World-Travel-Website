"""
Provider abstraction (Adapter pattern).

Every flight source — a GDS (Amadeus/Sabre/Travelport), an NDC aggregator
(Duffel), or a consolidator API — is wrapped behind `FlightProvider` so the
rest of the system only ever sees normalized `FlightOffer` objects.
Adding a new supplier = one new class, zero changes to booking/CRM code.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from decimal import Decimal


@dataclass(frozen=True)
class SearchQuery:
    origin: str
    destination: str
    depart_date: date
    return_date: date | None = None
    adults: int = 1
    children: int = 0
    infants: int = 0
    cabin: str = "ECONOMY"  # ECONOMY | PREMIUM_ECONOMY | BUSINESS | FIRST
    nonstop_only: bool = False
    currency: str = "USD"

    @property
    def passengers(self) -> int:
        return self.adults + self.children + self.infants

    def cache_key(self) -> str:
        return "search:" + ":".join(
            str(v)
            for v in (
                self.origin, self.destination, self.depart_date, self.return_date, self.adults,
                self.children, self.infants, self.cabin, self.nonstop_only, self.currency,
            )
        )


@dataclass
class Segment:
    carrier: str
    flight_number: str
    origin: str
    destination: str
    depart_at: datetime
    arrive_at: datetime


@dataclass
class FlightOffer:
    offer_id: str
    provider: str
    carrier: str
    carrier_name: str
    segments: list[Segment]
    cabin: str
    base_fare: Decimal  # total for all passengers, before taxes
    taxes: Decimal
    currency: str
    seats_left: int
    refundable: bool = False
    baggage: str = "1 carry-on"
    # Filled by the pricing engine, never by providers:
    markup: Decimal = Decimal("0")
    service_fee: Decimal = Decimal("0")
    meta: dict = field(default_factory=dict)

    @property
    def stops(self) -> int:
        return max(len(self.segments) - 1, 0)

    @property
    def duration_minutes(self) -> int:
        return int((self.segments[-1].arrive_at - self.segments[0].depart_at).total_seconds() // 60)

    @property
    def total(self) -> Decimal:
        return self.base_fare + self.taxes + self.markup + self.service_fee

    def to_dict(self) -> dict:
        d = asdict(self)
        for s in d["segments"]:
            s["depart_at"] = s["depart_at"].isoformat()
            s["arrive_at"] = s["arrive_at"].isoformat()
        for k in ("base_fare", "taxes", "markup", "service_fee"):
            d[k] = str(d[k])
        d.update(stops=self.stops, duration_minutes=self.duration_minutes, total=str(self.total))
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "FlightOffer":
        segs = [
            Segment(**{**s, "depart_at": datetime.fromisoformat(s["depart_at"]),
                       "arrive_at": datetime.fromisoformat(s["arrive_at"])})
            for s in d["segments"]
        ]
        fields_ = {k: d[k] for k in cls.__dataclass_fields__ if k in d and k != "segments"}
        for k in ("base_fare", "taxes", "markup", "service_fee"):
            fields_[k] = Decimal(str(fields_.get(k, "0")))
        return cls(segments=segs, **fields_)


@dataclass
class TicketResult:
    success: bool
    pnr: str = ""
    ticket_numbers: list[str] = field(default_factory=list)
    error: str = ""


class ProviderError(Exception):
    """Raised for supplier failures; the aggregator isolates these per provider."""


class FlightProvider(ABC):
    name: str = "base"

    @abstractmethod
    def search(self, query: SearchQuery) -> list[FlightOffer]:
        ...

    @abstractmethod
    def reprice(self, offer: FlightOffer) -> FlightOffer:
        """Confirm the fare is still available at this price (fares change fast)."""

    @abstractmethod
    def issue_ticket(self, offer: FlightOffer, passengers: list[dict]) -> TicketResult:
        ...
