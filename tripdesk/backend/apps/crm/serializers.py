from rest_framework import serializers

from .models import Lead, LeadActivity


class PublicLeadSerializer(serializers.ModelSerializer):
    """What the public website may send. Workflow fields are server-controlled."""

    website = serializers.CharField(required=False, allow_blank=True, write_only=True)  # honeypot

    class Meta:
        model = Lead
        fields = ["id", "full_name", "email", "phone", "origin", "destination", "depart_date", "return_date",
                  "passengers", "cabin", "notes", "utm_source", "utm_medium", "utm_campaign", "landing_page",
                  "contact_consent", "website"]
        read_only_fields = ["id"]

    def validate_phone(self, v):
        digits = "".join(c for c in v if c.isdigit())
        if not 10 <= len(digits) <= 15:
            raise serializers.ValidationError("Enter a valid phone number.")
        return v

    def validate(self, attrs):
        if not attrs.get("contact_consent"):
            raise serializers.ValidationError({"contact_consent": "Consent is required so an agent can call you."})
        for f in ("origin", "destination"):
            if attrs.get(f):
                value = " ".join(attrs[f].split())  # tidy spaces, keep the customer's wording
                attrs[f] = value.upper() if len(value) == 3 and value.isalpha() else value
        return attrs


class ActivitySerializer(serializers.ModelSerializer):
    actor = serializers.CharField(source="actor.username", default=None)

    class Meta:
        model = LeadActivity
        fields = ["id", "kind", "message", "actor", "created_at"]


class LeadSerializer(serializers.ModelSerializer):
    assigned_to_name = serializers.CharField(source="assigned_to.username", default=None, read_only=True)
    sla_breached = serializers.BooleanField(read_only=True)

    class Meta:
        model = Lead
        fields = "__all__"
        read_only_fields = ["status", "source", "sla_due_at", "first_contacted_at", "created_at", "updated_at"]


class LeadDetailSerializer(LeadSerializer):
    activities = ActivitySerializer(many=True, read_only=True)
