import secrets
import string

from django.conf import settings
from django.db import models, transaction
from django.utils import timezone

from . import state
from .state import InvalidTransition


def make_reference() -> str:
    alphabet = string.ascii_uppercase.replace("O", "").replace("I", "") + "23456789"
    return "WT-" + "".join(secrets.choice(alphabet) for _ in range(7))


class Booking(models.Model):
    class Status(models.TextChoices):
        DRAFT = state.DRAFT, "Draft"
        PAYMENT_PENDING = state.PAYMENT_PENDING, "Awaiting payment"
        PAID = state.PAID, "Paid"
        TICKETED = state.TICKETED, "Ticketed"
        TICKETING_FAILED = state.TICKETING_FAILED, "Ticketing failed"
        CANCELLED = state.CANCELLED, "Cancelled"
        EXPIRED = state.EXPIRED, "Expired"
        REFUNDED = state.REFUNDED, "Refunded"

    reference = models.CharField(max_length=12, unique=True, default=make_reference, editable=False)
    lead = models.ForeignKey("crm.Lead", null=True, blank=True, on_delete=models.SET_NULL, related_name="bookings")
    agent = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="bookings")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT, db_index=True)
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=32, blank=True)
    # Immutable snapshot of the offer at quote time: the customer pays exactly what they were shown.
    offer_snapshot = models.JSONField()
    provider = models.CharField(max_length=30)
    base_fare = models.DecimalField(max_digits=10, decimal_places=2)
    taxes = models.DecimalField(max_digits=10, decimal_places=2)
    markup = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    service_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3, default="USD")
    pnr = models.CharField(max_length=12, blank=True)
    hold_expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.reference

    @property
    def customer_fare(self):
        """Fare shown to the customer: our markup is part of the fare, the service fee is its own line."""
        return self.base_fare + self.markup

    def transition(self, to: str, actor=None, **meta) -> "Booking":
        """Atomically move to `to`, or raise InvalidTransition. Row-locked against races
        (e.g. a webhook and an agent cancelling at the same moment)."""
        with transaction.atomic():
            locked = Booking.objects.select_for_update().get(pk=self.pk)
            if not state.can_transition(locked.status, to):
                raise InvalidTransition(f"{locked.reference}: {locked.status} -> {to} is not allowed")
            old = locked.status
            locked.status = to
            locked.save(update_fields=["status", "updated_at"])
            BookingEvent.objects.create(booking=locked, from_status=old, to_status=to, actor=actor, meta=meta)
        self.status = to
        return self


class Passenger(models.Model):
    class Type(models.TextChoices):
        ADULT = "ADT"
        CHILD = "CHD"
        INFANT = "INF"

    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="passengers")
    pax_type = models.CharField(max_length=3, choices=Type.choices, default=Type.ADULT)
    title = models.CharField(max_length=8, blank=True)
    first_name = models.CharField(max_length=60)
    last_name = models.CharField(max_length=60)
    date_of_birth = models.DateField()
    ticket_number = models.CharField(max_length=20, blank=True)


class Payment(models.Model):
    """We never see or store card data: the gateway's hosted page collects it (PCI-DSS SAQ-A scope)."""

    class Status(models.TextChoices):
        CREATED = "created"
        SUCCEEDED = "succeeded"
        FAILED = "failed"
        REFUNDED = "refunded"

    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="payments")
    gateway = models.CharField(max_length=20)
    gateway_session_id = models.CharField(max_length=120, unique=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.CREATED)
    created_at = models.DateTimeField(default=timezone.now)


class WebhookEvent(models.Model):
    """Idempotency ledger: gateways retry webhooks, we must process each event once."""

    event_id = models.CharField(max_length=120, unique=True)
    event_type = models.CharField(max_length=60)
    payload = models.JSONField()
    received_at = models.DateTimeField(default=timezone.now)


class BookingEvent(models.Model):
    """Append-only audit trail of every status change (who, when, why)."""

    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="events")
    from_status = models.CharField(max_length=20)
    to_status = models.CharField(max_length=20)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    meta = models.JSONField(default=dict)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["created_at", "id"]
