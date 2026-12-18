from decimal import Decimal

from django.db import models


class MarkupRule(models.Model):
    """
    Revenue rules managed by the business from Django admin — no deploy needed
    to change margins. The most specific matching rule wins (highest priority).
    Blank match fields mean "any".
    """

    name = models.CharField(max_length=100)
    origin = models.CharField(max_length=3, blank=True, help_text="IATA code, blank = any")
    destination = models.CharField(max_length=3, blank=True)
    carrier = models.CharField(max_length=2, blank=True)
    cabin = models.CharField(max_length=20, blank=True)
    markup_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0"))
    markup_fixed = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0"))
    service_fee_per_pax = models.DecimalField(
        max_digits=8, decimal_places=2, default=Decimal("0"),
        help_text="Disclosed to the customer as a separate line before payment.",
    )
    priority = models.IntegerField(default=0)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-priority", "id"]

    def __str__(self):
        return self.name

    def matches(self, offer) -> bool:
        first, last = offer.segments[0], offer.segments[-1]
        return (
            (not self.origin or self.origin == first.origin)
            and (not self.destination or self.destination == last.destination)
            and (not self.carrier or self.carrier == offer.carrier)
            and (not self.cabin or self.cabin == offer.cabin)
        )
