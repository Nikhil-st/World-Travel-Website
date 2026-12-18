from datetime import date

from rest_framework import serializers

from .models import Booking, BookingEvent, Passenger


class PassengerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Passenger
        fields = ["pax_type", "title", "first_name", "last_name", "date_of_birth", "ticket_number"]
        read_only_fields = ["ticket_number"]

    def validate_date_of_birth(self, v):
        if v >= date.today():
            raise serializers.ValidationError("Date of birth must be in the past.")
        return v

    def validate(self, attrs):
        # Names must match the passport exactly; airlines reject most special characters.
        for f in ("first_name", "last_name"):
            if not attrs[f].replace(" ", "").replace("-", "").isalpha():
                raise serializers.ValidationError({f: "Use letters only, as printed on the passport."})
            attrs[f] = attrs[f].strip().upper()
        return attrs


class CreateBookingSerializer(serializers.Serializer):
    offer_id = serializers.CharField()
    lead_id = serializers.IntegerField(required=False, allow_null=True)
    contact_email = serializers.EmailField(required=False, allow_blank=True)
    contact_phone = serializers.CharField(required=False, allow_blank=True)
    passengers = PassengerSerializer(many=True)

    def validate_passengers(self, v):
        if not 1 <= len(v) <= 9:
            raise serializers.ValidationError("Between 1 and 9 passengers.")
        if not any(p["pax_type"] == "ADT" for p in v):
            raise serializers.ValidationError("At least one adult is required.")
        return v


class EventSerializer(serializers.ModelSerializer):
    actor = serializers.CharField(source="actor.username", default=None)

    class Meta:
        model = BookingEvent
        fields = ["from_status", "to_status", "actor", "meta", "created_at"]


class BookingSerializer(serializers.ModelSerializer):
    passengers = PassengerSerializer(many=True, read_only=True)
    events = EventSerializer(many=True, read_only=True)
    agent = serializers.CharField(source="agent.username", default=None)

    class Meta:
        model = Booking
        fields = "__all__"
