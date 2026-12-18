from datetime import date

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle

from .locations import UnknownLocation, location_suggestions, resolve_airport
from .providers.base import SearchQuery
from .services import search_flights

CABINS = ["ECONOMY", "PREMIUM_ECONOMY", "BUSINESS", "FIRST"]


class SearchSerializer(serializers.Serializer):
    origin = serializers.CharField(max_length=100, help_text="City or airport, e.g. 'New York' or 'JFK'")
    destination = serializers.CharField(max_length=100, help_text="City or airport, e.g. 'London' or 'LHR'")
    depart_date = serializers.DateField()
    return_date = serializers.DateField(required=False, allow_null=True)
    adults = serializers.IntegerField(min_value=1, max_value=9, default=1)
    children = serializers.IntegerField(min_value=0, max_value=8, default=0)
    infants = serializers.IntegerField(min_value=0, max_value=4, default=0)
    cabin = serializers.ChoiceField(CABINS, default="ECONOMY")
    nonstop_only = serializers.BooleanField(default=False)
    sort = serializers.ChoiceField(["price", "duration", "departure"], default="price")

    def validate(self, attrs):
        errors = {}
        for field in ("origin", "destination"):
            try:
                attrs[field] = resolve_airport(attrs[field])
            except UnknownLocation as exc:
                errors[field] = str(exc)
        if errors:
            raise serializers.ValidationError(errors)
        if attrs["origin"] == attrs["destination"]:
            raise serializers.ValidationError("Origin and destination must differ.")
        if attrs["depart_date"] < date.today():
            raise serializers.ValidationError({"depart_date": "Cannot be in the past."})
        if attrs.get("return_date") and attrs["return_date"] < attrs["depart_date"]:
            raise serializers.ValidationError({"return_date": "Must be on or after departure."})
        if attrs["infants"] > attrs["adults"]:
            raise serializers.ValidationError({"infants": "Each infant needs an accompanying adult."})
        if attrs["adults"] + attrs["children"] > 9:
            raise serializers.ValidationError("Maximum 9 seated passengers per booking.")
        return attrs


class FlightSearchThrottle(SimpleRateThrottle):
    """Search hits paid supplier APIs, so it gets its own tighter budget."""

    scope = "search"

    def get_cache_key(self, request, view):
        ident = request.user.pk if request.user.is_authenticated else self.get_ident(request)
        return self.cache_format % {"scope": self.scope, "ident": ident}


@extend_schema(parameters=[SearchSerializer], responses=OpenApiTypes.OBJECT)
@api_view(["GET"])
@permission_classes([AllowAny])
@throttle_classes([FlightSearchThrottle])
def flight_search(request):
    """Public flight search (used by the website and the agent console)."""
    ser = SearchSerializer(data=request.query_params)
    ser.is_valid(raise_exception=True)
    data = dict(ser.validated_data)
    sort = data.pop("sort")
    return Response(search_flights(SearchQuery(**data), sort=sort))


@extend_schema(responses=OpenApiTypes.OBJECT)
@api_view(["GET"])
@permission_classes([AllowAny])
def locations(request):
    """Autocomplete list for city/airport inputs."""
    q = request.query_params.get("q", "").strip().lower()[:100]
    items = location_suggestions()
    if q:
        items = [i for i in items if q in i.lower()]
    return Response({"results": items[:20] if q else items})
