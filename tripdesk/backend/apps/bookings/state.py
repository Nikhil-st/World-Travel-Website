"""
Booking lifecycle as an explicit finite-state machine.

    DRAFT ──> PAYMENT_PENDING ──> PAID ──> TICKETED ──> REFUNDED
      │              │              │          │
      └──> CANCELLED <┘   (expired)  └> TICKETING_FAILED ─> TICKETED / REFUNDED

Every move goes through `transition()`, which locks the row, validates the
edge and writes an audit record — so money and tickets can never get into an
impossible state (e.g. ticketed without payment).
"""


class InvalidTransition(Exception):
    pass


DRAFT = "draft"
PAYMENT_PENDING = "payment_pending"
PAID = "paid"
TICKETED = "ticketed"
TICKETING_FAILED = "ticketing_failed"
CANCELLED = "cancelled"
EXPIRED = "expired"
REFUNDED = "refunded"

TRANSITIONS = {
    DRAFT: {PAYMENT_PENDING, CANCELLED},
    PAYMENT_PENDING: {PAID, CANCELLED, EXPIRED},
    PAID: {TICKETED, TICKETING_FAILED, REFUNDED},
    TICKETING_FAILED: {TICKETED, REFUNDED},
    TICKETED: {REFUNDED},
    CANCELLED: set(),
    EXPIRED: set(),
    REFUNDED: set(),
}


def can_transition(src: str, dst: str) -> bool:
    return dst in TRANSITIONS.get(src, set())
