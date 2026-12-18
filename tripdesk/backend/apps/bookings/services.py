from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from apps.crm.models import Lead
from apps.crm.notifications import send_payment_link, send_ticket_confirmation
from apps.crm.services import change_status
from apps.travel.providers.base import FlightOffer
from apps.travel.providers.registry import get_provider
from apps.travel.services import get_cached_offer, reprice_offer

from . import state
from .models import Booking, Passenger, Payment, WebhookEvent
from .payments import get_gateway

log = logging.getLogger(__name__)
SIGNER_SALT = "tripdesk.payment-link"


class OfferUnavailable(Exception):
    pass


@transaction.atomic
def create_booking(*, offer_id: str, passengers: list[dict], agent, lead: Lead | None = None,
                   contact_email: str = "", contact_phone: str = "") -> Booking:
    offer = get_cached_offer(offer_id)
    if offer is None:
        raise OfferUnavailable("Offer expired — please search again.")
    offer = reprice_offer(offer)  # fares move: confirm price with the supplier before quoting
    booking = Booking.objects.create(
        lead=lead, agent=agent, offer_snapshot=offer.to_dict(), provider=offer.provider,
        base_fare=offer.base_fare, taxes=offer.taxes, markup=offer.markup, service_fee=offer.service_fee,
        total=offer.total, currency=offer.currency,
        contact_email=contact_email or (lead.email if lead else ""),
        contact_phone=contact_phone or (lead.phone if lead else ""),
    )
    Passenger.objects.bulk_create([Passenger(booking=booking, **p) for p in passengers])
    if lead and lead.status in (Lead.Status.CONTACTED,):
        change_status(lead, Lead.Status.QUOTED, actor=agent, note=f"Quote {booking.reference} {booking.currency} {booking.total}")
    return booking


def payment_link_token(booking: Booking) -> str:
    return signing.TimestampSigner(salt=SIGNER_SALT).sign(booking.reference)


def booking_from_token(token: str) -> Booking:
    """Raises signing.BadSignature / SignatureExpired for tampered or stale links."""
    ref = signing.TimestampSigner(salt=SIGNER_SALT).unsign(token, max_age=settings.PAYMENT_LINK_MAX_AGE)
    return Booking.objects.get(reference=ref)


def issue_payment_link(booking: Booking, actor=None) -> str:
    if booking.status == Booking.Status.DRAFT:
        booking.hold_expires_at = timezone.now() + timedelta(minutes=settings.BOOKING_HOLD_MINUTES)
        booking.save(update_fields=["hold_expires_at"])
        booking.transition(state.PAYMENT_PENDING, actor=actor)
    elif booking.status != Booking.Status.PAYMENT_PENDING:
        raise state.InvalidTransition(f"Cannot send payment link for a {booking.status} booking")
    url = settings.SITE_URL.rstrip("/") + reverse("pay", args=[payment_link_token(booking)])
    transaction.on_commit(lambda: send_payment_link(booking, url))
    return url


def start_checkout(booking: Booking) -> str:
    if booking.status != Booking.Status.PAYMENT_PENDING:
        raise state.InvalidTransition("This booking is not awaiting payment.")
    if booking.hold_expires_at and booking.hold_expires_at < timezone.now():
        booking.transition(state.EXPIRED, reason="hold expired")
        raise state.InvalidTransition("This fare hold has expired. Please contact your agent.")
    gw = get_gateway()
    base = settings.SITE_URL.rstrip("/")
    session = gw.create_checkout(booking, success_url=f"{base}/pay/done/{booking.reference}/", cancel_url=base)
    Payment.objects.create(booking=booking, gateway=gw.name, gateway_session_id=session.session_id,
                           amount=booking.total, currency=booking.currency)
    return session.redirect_url


def handle_webhook_event(event: dict) -> str:
    """Process a verified gateway event exactly once. Returns a short outcome string."""
    try:
        with transaction.atomic():
            WebhookEvent.objects.create(event_id=event["id"], event_type=event["type"], payload=event)
    except IntegrityError:
        return "duplicate"

    if event["type"] != "checkout.session.completed":
        return "ignored"

    obj = event["data"]["object"]
    payment = Payment.objects.select_related("booking").get(gateway_session_id=obj["id"])
    booking = payment.booking
    # Defence in depth: the amount paid must match what we quoted.
    if int(round(float(payment.amount) * 100)) != int(obj["amount_total"]):
        log.error("Amount mismatch on %s", booking.reference)
        payment.status = Payment.Status.FAILED
        payment.save(update_fields=["status"])
        return "amount_mismatch"

    payment.status = Payment.Status.SUCCEEDED
    payment.save(update_fields=["status"])
    booking.transition(state.PAID, gateway_event=event["id"])
    if booking.lead_id:
        lead = booking.lead
        if lead.status == Lead.Status.QUOTED:
            change_status(lead, Lead.Status.WON, note=f"Paid {booking.reference}")
    # In production this is a Celery task with retries; inline keeps the demo self-contained.
    ticket(booking)
    return "processed"


def ticket(booking: Booking) -> Booking:
    offer = FlightOffer.from_dict(booking.offer_snapshot)
    pax = list(booking.passengers.all())
    result = get_provider(booking.provider).issue_ticket(
        offer, [{"first_name": p.first_name, "last_name": p.last_name} for p in pax]
    )
    if not result.success:
        booking.transition(state.TICKETING_FAILED, error=result.error)
        return booking
    with transaction.atomic():
        booking.pnr = result.pnr
        booking.save(update_fields=["pnr"])
        for p, num in zip(pax, result.ticket_numbers, strict=True):
            p.ticket_number = num
            p.save(update_fields=["ticket_number"])
        booking.transition(state.TICKETED, pnr=result.pnr)
    transaction.on_commit(lambda: send_ticket_confirmation(booking))
    return booking


def expire_stale_holds() -> int:
    """Run every minute from cron/Celery beat: frees inventory held by unpaid quotes."""
    n = 0
    for b in Booking.objects.filter(status=Booking.Status.PAYMENT_PENDING, hold_expires_at__lt=timezone.now()):
        try:
            b.transition(state.EXPIRED, reason="hold expired")
            n += 1
        except state.InvalidTransition:
            pass
    return n
