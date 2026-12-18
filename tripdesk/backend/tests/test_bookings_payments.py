import json
import time
from datetime import timedelta

import pytest
from django.core import signing
from django.utils import timezone

from apps.bookings import state
from apps.bookings.models import Booking, Payment, WebhookEvent
from apps.bookings.payments import SignatureError, sign_payload, verify_signature
from apps.bookings.services import booking_from_token, expire_stale_holds, payment_link_token
from apps.crm.models import Lead

PAX = [{"pax_type": "ADT", "title": "MS", "first_name": "Maria", "last_name": "Lopez", "date_of_birth": "1990-04-02"}]


def _offer_id(api, future):
    r = api.get("/api/v1/flights/search/", {"origin": "JFK", "destination": "LHR", "depart_date": future})
    return r.json()["offers"][0]


def _webhook(client, session_id, amount_cents, event_id=None, secret=None):
    event = {"id": event_id or f"evt_{session_id}", "type": "checkout.session.completed",
             "data": {"object": {"id": session_id, "amount_total": amount_cents}}}
    body = json.dumps(event).encode()
    return client.post("/api/v1/payments/webhook/", data=body, content_type="application/json",
                       HTTP_X_SIGNATURE=sign_payload(body, secret=secret))


@pytest.fixture
def booking(agent_api, agent, rules, future):
    lead = Lead.objects.create(full_name="Maria", phone="+15551234567", email="m@example.com",
                               assigned_to=agent, status="contacted")
    offer = _offer_id(agent_api, future)
    r = agent_api.post("/api/v1/bookings/", {"offer_id": offer["offer_id"], "lead_id": lead.id, "passengers": PAX},
                       format="json")
    assert r.status_code == 201, r.json()
    return Booking.objects.get(reference=r.json()["reference"])


def test_booking_snapshots_price_and_quotes_lead(booking):
    assert booking.status == "draft"
    assert booking.total == booking.base_fare + booking.taxes + booking.markup + booking.service_fee
    assert booking.passengers.get().first_name == "MARIA"  # normalised to passport format
    assert booking.lead.status == "quoted"


def test_expired_offer_is_rejected(agent_api, db):
    r = agent_api.post("/api/v1/bookings/", {"offer_id": "MOCK-nope", "passengers": PAX}, format="json")
    assert r.status_code == 410


def test_passenger_validation(agent_api, rules, future):
    offer = _offer_id(agent_api, future)
    bad = [{**PAX[0], "first_name": "M@ria"}]
    assert agent_api.post("/api/v1/bookings/", {"offer_id": offer["offer_id"], "passengers": bad},
                          format="json").status_code == 400
    child_only = [{**PAX[0], "pax_type": "CHD"}]
    assert agent_api.post("/api/v1/bookings/", {"offer_id": offer["offer_id"], "passengers": child_only},
                          format="json").status_code == 400


def test_invalid_transition_blocked_and_audited(booking):
    with pytest.raises(state.InvalidTransition):
        booking.transition(state.TICKETED)  # cannot ticket without payment
    booking.transition(state.PAYMENT_PENDING)
    assert list(booking.events.values_list("to_status", flat=True)) == ["payment_pending"]


def test_payment_link_is_signed_and_tamper_proof(booking):
    token = payment_link_token(booking)
    assert booking_from_token(token) == booking
    with pytest.raises(signing.BadSignature):
        booking_from_token(token[:-2] + "xx")


def test_full_happy_path(client, agent_api, booking, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        r = agent_api.post(f"/api/v1/bookings/{booking.reference}/payment-link/")
    assert r.status_code == 200
    path = r.json()["url"].replace("http://testserver", "")
    page = client.get(path)
    assert page.status_code == 200 and b"noindex" in page.content
    assert str(booking.total).encode() in page.content
    # Itemised lines shown to the customer must add up to what they are charged.
    assert booking.customer_fare + booking.taxes + booking.service_fee == booking.total
    assert str(booking.customer_fare).encode() in page.content

    redirect = client.post(path)
    assert redirect.status_code == 302
    payment = Payment.objects.get(booking=booking)
    with django_capture_on_commit_callbacks(execute=True):
        r = _webhook(client, payment.gateway_session_id, int(payment.amount * 100))
    assert r.json()["result"] == "processed"
    booking.refresh_from_db()
    assert booking.status == "ticketed" and len(booking.pnr) == 6
    assert booking.passengers.get().ticket_number
    assert booking.lead.status == "won"
    assert list(booking.events.values_list("to_status", flat=True)) == ["payment_pending", "paid", "ticketed"]


def test_webhook_is_idempotent(client, agent_api, booking):
    agent_api.post(f"/api/v1/bookings/{booking.reference}/payment-link/")
    client.post(f"/pay/{payment_link_token(booking)}/")
    p = Payment.objects.get()
    assert _webhook(client, p.gateway_session_id, int(p.amount * 100)).json()["result"] == "processed"
    assert _webhook(client, p.gateway_session_id, int(p.amount * 100)).json()["result"] == "duplicate"
    assert WebhookEvent.objects.count() == 1


def test_webhook_rejects_bad_signature(client, db):
    r = _webhook(client, "cs_x", 100, secret="attacker-secret")
    assert r.status_code == 400 and r.json()["error"]["code"] == "bad_signature"


def test_webhook_rejects_replay():
    body = b'{"id":"evt"}'
    old = sign_payload(body, timestamp=int(time.time()) - 3600)
    with pytest.raises(SignatureError, match="tolerance"):
        verify_signature(body, old)


def test_amount_mismatch_never_marks_paid(client, agent_api, booking):
    agent_api.post(f"/api/v1/bookings/{booking.reference}/payment-link/")
    client.post(f"/pay/{payment_link_token(booking)}/")
    p = Payment.objects.get()
    assert _webhook(client, p.gateway_session_id, 100).json()["result"] == "amount_mismatch"
    booking.refresh_from_db()
    assert booking.status == "payment_pending"


def test_holds_expire(agent_api, booking):
    agent_api.post(f"/api/v1/bookings/{booking.reference}/payment-link/")
    Booking.objects.filter(pk=booking.pk).update(hold_expires_at=timezone.now() - timedelta(minutes=1))
    assert expire_stale_holds() == 1
    booking.refresh_from_db()
    assert booking.status == "expired"


def test_cancel_conflict_returns_409(agent_api, booking):
    booking.transition(state.CANCELLED)
    r = agent_api.post(f"/api/v1/bookings/{booking.reference}/cancel/")
    assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_transition"
