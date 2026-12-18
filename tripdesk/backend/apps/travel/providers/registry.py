from __future__ import annotations

from django.conf import settings

from .amadeus import AmadeusProvider
from .base import FlightProvider
from .mock_gds import MockGDSProvider

PROVIDERS: dict[str, type[FlightProvider]] = {
    MockGDSProvider.name: MockGDSProvider,
    AmadeusProvider.name: AmadeusProvider,
}


def enabled_providers() -> list[FlightProvider]:
    return [PROVIDERS[name]() for name in settings.TRAVEL_PROVIDERS if name in PROVIDERS]


def get_provider(name: str) -> FlightProvider:
    return PROVIDERS[name]()
