"""
Payment gateway abstraction + webhook signature verification.

`MockGateway` behaves like Stripe Checkout / Razorpay Payment Links: we create
a hosted session, the customer pays on the gateway's page, and the gateway
calls our webhook. The signature scheme (`t=<unix>,v1=<hmac_sha256>`) mirrors
Stripe's so swapping in the real SDK is mechanical.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass

from django.conf import settings


@dataclass
class CheckoutSession:
    session_id: str
    redirect_url: str


class PaymentGateway:
    name = "base"

    def create_checkout(self, booking, success_url: str, cancel_url: str) -> CheckoutSession:
        raise NotImplementedError

    def refund(self, payment) -> bool:
        raise NotImplementedError


class MockGateway(PaymentGateway):
    name = "mock"

    def create_checkout(self, booking, success_url, cancel_url):
        sid = "cs_test_" + secrets.token_hex(12)
        return CheckoutSession(sid, f"/pay/mock-gateway/{sid}/")

    def refund(self, payment):
        return True


class StripeGateway(PaymentGateway):  # pragma: no cover - requires live keys
    name = "stripe"

    def create_checkout(self, booking, success_url, cancel_url):
        import stripe

        session = stripe.checkout.Session.create(
            mode="payment",
            line_items=[{
                "price_data": {
                    "currency": booking.currency.lower(),
                    "unit_amount": int(booking.total * 100),
                    "product_data": {"name": f"Flight booking {booking.reference}"},
                },
                "quantity": 1,
            }],
            metadata={"booking": booking.reference},
            success_url=success_url, cancel_url=cancel_url,
            idempotency_key=f"checkout-{booking.reference}",
        )
        return CheckoutSession(session.id, session.url)

    def refund(self, payment):
        import stripe

        stripe.Refund.create(payment_intent=payment.gateway_session_id)
        return True


GATEWAYS = {"mock": MockGateway, "stripe": StripeGateway}


def get_gateway() -> PaymentGateway:
    return GATEWAYS[settings.PAYMENT_GATEWAY]()


# --- Webhook signatures --------------------------------------------------------
class SignatureError(Exception):
    pass


def sign_payload(payload: bytes, secret: str | None = None, timestamp: int | None = None) -> str:
    secret = secret or settings.PAYMENT_WEBHOOK_SECRET
    ts = timestamp or int(time.time())
    mac = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={ts},v1={mac}"


def verify_signature(payload: bytes, header: str, secret: str | None = None, tolerance: int | None = None) -> dict:
    """Constant-time HMAC check + timestamp window (blocks forged and replayed webhooks)."""
    secret = secret or settings.PAYMENT_WEBHOOK_SECRET
    tolerance = settings.PAYMENT_WEBHOOK_TOLERANCE if tolerance is None else tolerance
    try:
        parts = dict(p.split("=", 1) for p in header.split(","))
        ts, received = int(parts["t"]), parts["v1"]
    except (ValueError, KeyError, AttributeError):
        raise SignatureError("Malformed signature header")
    if abs(time.time() - ts) > tolerance:
        raise SignatureError("Timestamp outside tolerance (possible replay)")
    expected = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, received):
        raise SignatureError("Signature mismatch")
    return json.loads(payload)
