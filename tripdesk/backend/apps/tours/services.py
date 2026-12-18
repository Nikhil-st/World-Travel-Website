from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.core.mail import EmailMultiAlternatives, mail_admins
from django.db import transaction
from django.db.models import Case, IntegerField, Q, Value, When
from django.template.loader import render_to_string
from django.utils import timezone

from .models import BookingStatusChange, EmailLog, TravelBooking, TravelDestination

log = logging.getLogger(__name__)
SEARCH_FIELDS = ("name", "country", "region", "tagline", "description", "category", "highlights")
SORTS = {"price": ("price_from", "name"), "-price": ("-price_from", "name"), "name": ("name",)}
Status = TravelBooking.Status

# Which statuses staff may move a booking to, from each status
ALLOWED_STATUS_CHANGES = {
    Status.RECEIVED: {Status.CONFIRMED, Status.CANCELLED},
    Status.CONFIRMED: {Status.CANCELLED, Status.RECEIVED},
    Status.CANCEL_REQUESTED: {Status.CANCELLED, Status.CONFIRMED},
    Status.CANCELLED: {Status.RECEIVED},
}
# Statuses the customer is emailed about
NOTIFY_ON = {Status.CONFIRMED, Status.CANCELLED}


class StatusChangeNotAllowed(ValueError):
    pass


class _SkipDelivery(Exception):
    """Internal: record the email in the log without sending it (demo data)."""


# --- Search ------------------------------------------------------------------------
def search_destinations(q: str = "", region: str = "", category: str = "", max_price=None, sort: str = ""):
    """Every word must match somewhere (name, country, region, description, highlights…).

    "beach india" -> Goa; "paris" -> Paris; "PARIS" and "  paris " behave the same.
    """
    qs = TravelDestination.objects.filter(is_active=True)
    words = (q or "").split()[:8]  # cap words so a pasted paragraph can't build a huge query
    # A place name ("India", "Europe", "Middle East") means *that place*, not any description that mentions it:
    # "india beach" must find Goa, not Bali ("...over the Indian Ocean").
    places = {p.lower() for p in qs.values_list("region", flat=True)} | {c.lower() for c in qs.values_list("country", flat=True)}
    phrase = " ".join(words).lower()
    if phrase in places:
        return _order(qs.filter(Q(region__iexact=phrase) | Q(country__iexact=phrase)), region, category, max_price, sort)
    for word in words:
        if word.lower() in places:
            qs = qs.filter(Q(region__iexact=word) | Q(country__iexact=word))
            continue
        cond = Q()
        for f in SEARCH_FIELDS:
            cond |= Q(**{f"{f}__icontains": word})
        # "beach" should also find the Beach category by its label
        for value, label in TravelDestination.Category.choices:
            if word.lower() in label.lower():
                cond |= Q(category=value)
        qs = qs.filter(cond)
    return _order(qs, region, category, max_price, sort, relevance_to=phrase)


def _order(qs, region, category, max_price, sort, relevance_to: str = ""):
    if region:
        qs = qs.filter(region__iexact=region)
    if category:
        qs = qs.filter(category=category)
    if max_price is not None:
        qs = qs.filter(price_from__lte=max_price)
    if sort in SORTS:
        return qs.order_by(*SORTS[sort])
    if relevance_to:
        # Best match first: name starts with the text > name contains it > country/region > description only
        first = relevance_to.split()[0]
        qs = qs.annotate(rank=Case(
            When(name__istartswith=relevance_to, then=Value(0)),
            When(name__icontains=relevance_to, then=Value(1)),
            When(name__icontains=first, then=Value(2)),
            When(Q(country__icontains=first) | Q(region__icontains=first), then=Value(3)),
            default=Value(4), output_field=IntegerField()))
        return qs.order_by("rank", "-featured", "sort_order", "name")
    return qs.order_by("-featured", "sort_order", "name")


# --- Bookings ------------------------------------------------------------------------
@transaction.atomic
def create_booking(data: dict) -> tuple[TravelBooking, bool]:
    """Save a booking. A double-click or refresh within 10 minutes returns the same booking
    instead of creating a duplicate. Returns (booking, created)."""
    recent = timezone.now() - timedelta(minutes=10)
    existing = TravelBooking.objects.filter(
        email=data["email"], destination=data["destination"], travel_date=data["travel_date"], created_at__gte=recent
    ).first()
    if existing:
        return existing, False
    booking = TravelBooking.objects.create(**data)
    BookingStatusChange.objects.create(booking=booking, to_status=booking.status, actor_label="Customer",
                                       note="Booked on the website", customer_notified=True)
    transaction.on_commit(lambda: _after_booking(booking))
    return booking, True


def _after_booking(booking: TravelBooking):
    send_booking_email(booking, "received")
    try:
        mail_admins(f"New booking {booking.reference}",
                    f"{booking.full_name} <{booking.email}> · {booking.destination_name} · "
                    f"{booking.travel_date} · {booking.travellers} traveller(s)")
    except Exception:
        log.exception("admin notification failed for %s", booking.reference)
    _create_agent_lead(booking)


def find_booking(reference: str, email: str) -> TravelBooking | None:
    """Both must match: a reference alone is not enough to see someone's booking."""
    ref = (reference or "").strip().upper().replace(" ", "")
    if ref and not ref.startswith("TB-"):
        ref = "TB-" + ref.removeprefix("TB")
    return TravelBooking.objects.filter(reference=ref, email__iexact=(email or "").strip()).first()


@transaction.atomic
def change_status(booking: TravelBooking, new_status: str, *, by=None, note: str = "", notify: bool = True,
                  actor_label: str | None = None, enforce_rules: bool = True) -> TravelBooking:
    """The only way a booking's status changes: validates the move, records history,
    and emails the customer when it matters to them."""
    locked = TravelBooking.objects.select_for_update().get(pk=booking.pk)
    old = locked.status
    if new_status == old:
        return locked
    if new_status not in Status.values:
        raise StatusChangeNotAllowed(f"Unknown status “{new_status}”.")
    if enforce_rules and new_status not in ALLOWED_STATUS_CHANGES.get(old, set()):
        raise StatusChangeNotAllowed(f"A {Status(old).label.lower()} booking can't be marked {Status(new_status).label.lower()}.")
    locked.status = new_status
    locked.save(update_fields=["status", "updated_at"])
    will_notify = notify and new_status in NOTIFY_ON
    BookingStatusChange.objects.create(
        booking=locked, from_status=old, to_status=new_status, changed_by=by, note=note.strip()[:1000],
        actor_label=actor_label or (by.get_full_name() or by.get_username() if by else "System"),
        customer_notified=will_notify,
    )
    if will_notify:
        transaction.on_commit(lambda: send_booking_email(locked, new_status, note=note))
    booking.status = new_status
    return locked


def request_cancellation(booking: TravelBooking, reason: str = "") -> TravelBooking:
    if not booking.can_request_cancellation:
        raise StatusChangeNotAllowed("This booking can't be cancelled online. Please call us.")
    booking = change_status(booking, Status.CANCEL_REQUESTED, note=reason or "Requested by customer online",
                            notify=False, actor_label="Customer", enforce_rules=False)
    transaction.on_commit(lambda: send_booking_email(booking, "cancel_requested", note=reason))
    try:
        mail_admins(f"Cancellation requested: {booking.reference}", f"{booking.full_name} · {booking.destination_name}\n\n{reason}")
    except Exception:
        log.exception("admin notification failed")
    return booking


# --- Email ---------------------------------------------------------------------------
EMAILS = {
    "received": ("Booking received: {ref}", "We've received your booking request"),
    "confirmed": ("Booking confirmed: {ref}", "Your trip is confirmed"),
    "cancelled": ("Booking cancelled: {ref}", "Your booking has been cancelled"),
    "cancel_requested": ("Cancellation request received: {ref}", "We've received your cancellation request"),
}


def send_booking_email(booking: TravelBooking, kind: str, note: str = "", deliver: bool = True) -> EmailLog:
    """Send a branded HTML email (with a plain-text part) and keep a copy in the email log."""
    subject_tpl, headline = EMAILS[kind]
    ctx = {"b": booking, "kind": kind, "headline": headline, "note": note, "site_name": settings.SITE_NAME,
           "site_url": settings.SITE_URL.rstrip("/"), "support_phone": settings.SUPPORT_PHONE}
    subject = subject_tpl.format(ref=booking.reference)
    text = render_to_string("emails/booking.txt", ctx)
    html = render_to_string("emails/booking.html", ctx)
    entry = EmailLog(to=booking.email, subject=subject, body_text=text, body_html=html, booking=booking)
    try:
        if not deliver:
            raise _SkipDelivery
        msg = EmailMultiAlternatives(subject, text, settings.DEFAULT_FROM_EMAIL, [booking.email])
        msg.attach_alternative(html, "text/html")
        msg.send()
    except _SkipDelivery:
        pass
    except Exception as exc:  # email trouble must never lose a booking; the log shows it failed
        log.exception("booking email failed for %s", booking.reference)
        entry.sent, entry.error = False, str(exc)[:300]
    entry.save()
    return entry


def _create_agent_lead(booking: TravelBooking):
    """If the customer left a phone number, put the booking in the agents' call queue too."""
    if not booking.phone:
        return
    from apps.crm.services import create_lead

    try:
        create_lead({
            "full_name": booking.full_name, "email": booking.email, "phone": booking.phone,
            "destination": booking.destination.nearest_airport or booking.destination.name,
            "depart_date": booking.travel_date, "passengers": booking.travellers, "contact_consent": True,
            "notes": f"Website holiday booking {booking.reference}: {booking.destination_name}",
            "landing_page": booking.destination.get_absolute_url(),
        })
    except Exception:
        log.exception("could not create lead for %s", booking.reference)
