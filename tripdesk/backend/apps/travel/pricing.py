from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from .models import MarkupRule
from .providers.base import FlightOffer

CENT = Decimal("0.01")


def apply_pricing(offers: list[FlightOffer], passengers: int, rules=None) -> list[FlightOffer]:
    """Attach markup + service fee to each offer using the first matching rule.

    Money is always Decimal, rounded half-up to cents — never float.
    """
    rules = list(rules if rules is not None else MarkupRule.objects.filter(active=True))
    for offer in offers:
        rule = next((r for r in rules if r.matches(offer)), None)
        if rule is None:
            offer.markup = offer.service_fee = Decimal("0")
            continue
        pct = (offer.base_fare * rule.markup_percent / Decimal(100)).quantize(CENT, ROUND_HALF_UP)
        offer.markup = pct + rule.markup_fixed
        offer.service_fee = (rule.service_fee_per_pax * passengers).quantize(CENT, ROUND_HALF_UP)
        offer.meta["pricing_rule"] = rule.name
    return offers
