from datetime import timedelta

from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Q, Sum
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action, api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle

from apps.accounts.permissions import IsAgent

from .models import Lead, LeadActivity
from .serializers import LeadDetailSerializer, LeadSerializer, PublicLeadSerializer
from .services import change_status, create_lead


class LeadThrottle(SimpleRateThrottle):
    """Per-IP budget for the public form (SimpleRateThrottle: ScopedRateThrottle needs a view attr)."""

    scope = "leads"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


@extend_schema(request=PublicLeadSerializer, responses=OpenApiTypes.OBJECT)
@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([LeadThrottle])
def public_lead(request):
    """Website 'Get a callback' form. Rate-limited per IP, honeypot against bots."""
    ser = PublicLeadSerializer(data=request.data)
    ser.is_valid(raise_exception=True)
    data = dict(ser.validated_data)
    if data.pop("website", ""):  # bots fill hidden fields; pretend success, store nothing
        return Response({"ok": True}, status=status.HTTP_201_CREATED)
    lead, created = create_lead(data, referrer=request.META.get("HTTP_REFERER", ""))
    return Response({"ok": True, "reference": f"L{lead.pk:06d}", "created": created},
                    status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class LeadViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.UpdateModelMixin,
                  viewsets.GenericViewSet):
    """Agent console lead queue. Agents see their own leads; admins see all."""

    permission_classes = [IsAgent]
    queryset = Lead.objects.none()  # schema hint; real scoping in get_queryset

    def get_queryset(self):
        qs = Lead.objects.select_related("assigned_to")
        if not self.request.user.is_admin_role:
            qs = qs.filter(assigned_to=self.request.user)
        if s := self.request.query_params.get("status"):
            qs = qs.filter(status=s)
        if q := self.request.query_params.get("q"):
            qs = qs.filter(Q(full_name__icontains=q) | Q(phone__icontains=q) | Q(email__icontains=q))
        return qs

    def get_serializer_class(self):
        return LeadDetailSerializer if self.action == "retrieve" else LeadSerializer

    @extend_schema(request=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    def transition(self, request, pk=None):
        lead = self.get_object()
        try:
            change_status(lead, request.data.get("status", ""), actor=request.user, note=request.data.get("note", ""))
        except (ValueError, KeyError) as exc:
            return Response({"error": {"code": "invalid_transition", "message": str(exc)}}, status=409)
        return Response(LeadDetailSerializer(lead).data)

    @extend_schema(request=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    def note(self, request, pk=None):
        lead = self.get_object()
        kind = request.data.get("kind", LeadActivity.Kind.NOTE)
        if kind not in {LeadActivity.Kind.NOTE, LeadActivity.Kind.CALL}:
            kind = LeadActivity.Kind.NOTE
        LeadActivity.objects.create(lead=lead, actor=request.user, kind=kind, message=request.data.get("message", "")[:2000])
        return Response(LeadDetailSerializer(lead).data, status=201)


@extend_schema(responses=OpenApiTypes.OBJECT)
@api_view(["GET"])
@permission_classes([IsAgent])
def analytics_summary(request):
    """Funnel + attribution: which channels turn into tickets and revenue."""
    from apps.bookings.models import Booking

    days = min(int(request.query_params.get("days", 30)), 365)
    since = timezone.now() - timedelta(days=days)
    leads = Lead.objects.filter(created_at__gte=since)
    if not request.user.is_admin_role:
        leads = leads.filter(assigned_to=request.user)

    funnel = leads.aggregate(
        total=Count("id"),
        contacted=Count("id", filter=~Q(status=Lead.Status.NEW)),
        quoted=Count("id", filter=Q(status__in=[Lead.Status.QUOTED, Lead.Status.WON])),
        won=Count("id", filter=Q(status=Lead.Status.WON)),
        sla_breaches=Count("id", filter=Q(first_contacted_at__gt=F("sla_due_at"))),
    )
    response_time = leads.filter(first_contacted_at__isnull=False).aggregate(
        avg=Avg(ExpressionWrapper(F("first_contacted_at") - F("created_at"), output_field=DurationField()))
    )["avg"]

    ticketed = Booking.objects.filter(status=Booking.Status.TICKETED, created_at__gte=since, lead__in=leads)
    by_source = []
    for row in leads.values("source").annotate(leads=Count("id"), won=Count("id", filter=Q(status=Lead.Status.WON))):
        rev = ticketed.filter(lead__source=row["source"]).aggregate(r=Sum("total"), m=Sum("markup"), f=Sum("service_fee"))
        by_source.append({**row, "revenue": str(rev["r"] or 0), "margin": str((rev["m"] or 0) + (rev["f"] or 0)),
                          "conversion": round(100 * row["won"] / row["leads"], 1) if row["leads"] else 0})

    agents = list(
        leads.filter(assigned_to__isnull=False).values("assigned_to__username")
        .annotate(leads=Count("id"), won=Count("id", filter=Q(status=Lead.Status.WON)))
        .order_by("-won")
    )
    landing = list(
        leads.exclude(landing_page="").values("landing_page")
        .annotate(leads=Count("id"), won=Count("id", filter=Q(status=Lead.Status.WON))).order_by("-leads")[:10]
    )
    rev = ticketed.aggregate(r=Sum("total"), m=Sum("markup"), f=Sum("service_fee"))
    return Response({
        "days": days,
        "funnel": funnel,
        "conversion_rate": round(100 * funnel["won"] / funnel["total"], 1) if funnel["total"] else 0,
        "avg_first_response_minutes": round(response_time.total_seconds() / 60, 1) if response_time else None,
        "revenue": str(rev["r"] or 0),
        "gross_margin": str((rev["m"] or 0) + (rev["f"] or 0)),
        "by_source": sorted(by_source, key=lambda r: -r["leads"]),
        "agents": agents,
        "top_landing_pages": landing,
    })
