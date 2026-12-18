import json
import time

from django.core import signing
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action, api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.accounts.permissions import IsAgent
from apps.crm.models import Lead

from . import state
from .models import Booking, Payment
from .payments import SignatureError, sign_payload, verify_signature
from .serializers import BookingSerializer, CreateBookingSerializer
from .services import (
    OfferUnavailable,
    booking_from_token,
    create_booking,
    handle_webhook_event,
    issue_payment_link,
    start_checkout,
)


class BookingViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAgent]
    serializer_class = BookingSerializer
    lookup_field = "reference"
    queryset = Booking.objects.none()  # schema hint; real scoping in get_queryset

    def get_queryset(self):
        qs = Booking.objects.select_related("agent").prefetch_related("passengers", "events")
        if not self.request.user.is_admin_role:
            qs = qs.filter(agent=self.request.user)
        if s := self.request.query_params.get("status"):
            qs = qs.filter(status=s)
        return qs

    @extend_schema(request=CreateBookingSerializer, responses=BookingSerializer)
    def create(self, request):
        ser = CreateBookingSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        lead = None
        if d.get("lead_id"):
            lead = get_object_or_404(Lead, pk=d["lead_id"])
            if not request.user.is_admin_role and lead.assigned_to_id != request.user.id:
                raise Http404
        try:
            booking = create_booking(offer_id=d["offer_id"], passengers=d["passengers"], agent=request.user,
                                     lead=lead, contact_email=d.get("contact_email", ""),
                                     contact_phone=d.get("contact_phone", ""))
        except OfferUnavailable as exc:
            return Response({"error": {"code": "offer_unavailable", "message": str(exc)}}, status=410)
        return Response(BookingSerializer(booking).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=None, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"], url_path="payment-link")
    def payment_link(self, request, reference=None):
        booking = self.get_object()
        url = issue_payment_link(booking, actor=request.user)
        return Response({"url": url, "expires_at": booking.hold_expires_at})

    @action(detail=True, methods=["post"])
    def cancel(self, request, reference=None):
        booking = self.get_object()
        booking.transition(state.CANCELLED, actor=request.user, reason=request.data.get("reason", ""))
        return Response(BookingSerializer(booking).data)


@extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def payment_webhook(request):
    """Gateway -> us. Signature-verified, replay-protected, idempotent."""
    try:
        event = verify_signature(request.body, request.headers.get("X-Signature", ""))
    except SignatureError as exc:
        return Response({"error": {"code": "bad_signature", "message": str(exc)}}, status=400)
    return Response({"result": handle_webhook_event(event)})


# --- Customer-facing payment pages (server-rendered) --------------------------
def pay(request, token):
    try:
        booking = booking_from_token(token)
    except signing.SignatureExpired:
        return render(request, "bookings/pay_error.html", {"reason": "This payment link has expired."}, status=410)
    except (signing.BadSignature, Booking.DoesNotExist):
        raise Http404
    if request.method == "POST":
        try:
            return HttpResponseRedirect(start_checkout(booking))
        except state.InvalidTransition as exc:
            return render(request, "bookings/pay_error.html", {"reason": str(exc)}, status=409)
    return render(request, "bookings/pay.html", {"b": booking, "offer": booking.offer_snapshot, "token": token})


def mock_gateway(request, session_id):
    """Stands in for Stripe's hosted page in dev. 'Pay' fires a signed webhook at ourselves."""
    payment = get_object_or_404(Payment, gateway_session_id=session_id)
    if request.method == "POST":
        event = {
            "id": f"evt_{session_id}", "type": "checkout.session.completed", "created": int(time.time()),
            "data": {"object": {"id": session_id, "amount_total": int(payment.amount * 100),
                                "currency": payment.currency.lower()}},
        }
        body = json.dumps(event).encode()
        verify_signature(body, sign_payload(body))  # same path a real gateway call takes
        handle_webhook_event(event)
        return HttpResponseRedirect(f"/pay/done/{payment.booking.reference}/")
    return render(request, "bookings/mock_gateway.html", {"p": payment})


def pay_done(request, reference):
    booking = get_object_or_404(Booking, reference=reference)
    return render(request, "bookings/pay_done.html", {"b": booking})
