"""
Outbound notifications behind swappable backends (console in dev,
Twilio/MSG91 for SMS and SES/SendGrid for email in production).
In production these calls run in a Celery worker so a slow SMS API never
slows down the customer's request.
"""
from __future__ import annotations

import logging

from django.conf import settings
from django.core.mail import send_mail
from django.utils.module_loading import import_string

log = logging.getLogger(__name__)


class ConsoleSMSBackend:
    sent: list[tuple[str, str]] = []  # inspectable in tests

    def send(self, to: str, body: str):
        self.sent.append((to, body))
        log.info("SMS to %s: %s", to, body)


class TwilioSMSBackend:  # pragma: no cover - needs real credentials
    def send(self, to: str, body: str):
        import os

        from twilio.rest import Client

        Client(os.environ["TWILIO_SID"], os.environ["TWILIO_TOKEN"]).messages.create(
            to=to, from_=os.environ["TWILIO_FROM"], body=body
        )


def sms(to: str, body: str):
    try:
        import_string(settings.SMS_BACKEND)().send(to, body)
    except Exception:  # notifications must never break the business flow
        log.exception("SMS send failed")


def notify_new_lead(lead):
    if lead.contact_consent and lead.phone:
        sms(lead.phone, f"Hi {lead.full_name.split()[0]}, thanks for contacting {settings.SITE_NAME}. "
                        f"A travel specialist will call you shortly. Reply STOP to opt out.")
    if lead.assigned_to and lead.assigned_to.phone:
        sms(lead.assigned_to.phone, f"New lead #{lead.pk}: {lead.origin}->{lead.destination}. SLA {settings.LEAD_SLA_MINUTES}m.")


def send_payment_link(booking, url: str):
    body = (f"Your {settings.SITE_NAME} itinerary {booking.reference} is on hold. "
            f"Total {booking.currency} {booking.total} (all fees included). Pay securely: {url}")
    if booking.contact_email:
        try:
            send_mail(f"Complete your booking {booking.reference}", body, settings.DEFAULT_FROM_EMAIL,
                      [booking.contact_email])
        except Exception:
            log.exception("payment link email failed")
    if booking.contact_phone:
        sms(booking.contact_phone, body)


def send_ticket_confirmation(booking):
    body = f"Booking {booking.reference} confirmed. Airline PNR {booking.pnr}. Have a great trip!"
    if booking.contact_email:
        try:
            send_mail(f"Ticketed: {booking.reference}", body, settings.DEFAULT_FROM_EMAIL, [booking.contact_email])
        except Exception:
            log.exception("confirmation email failed")
    if booking.contact_phone:
        sms(booking.contact_phone, body)
