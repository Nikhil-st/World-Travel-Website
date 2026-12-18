from django.conf import settings
from django.db import models
from django.utils import timezone


class Lead(models.Model):
    """
    A travel enquiry. For a phone-first agency this is the core revenue object:
    website/SEO traffic -> lead -> agent call -> quote -> payment link -> ticket.
    """

    class Status(models.TextChoices):
        NEW = "new", "New"
        CONTACTED = "contacted", "Contacted"
        QUOTED = "quoted", "Quoted"
        WON = "won", "Won (booked)"
        LOST = "lost", "Lost"

    class Source(models.TextChoices):
        ORGANIC = "organic", "Organic search"
        PAID = "paid", "Paid search"
        SOCIAL = "social", "Social"
        REFERRAL = "referral", "Referral"
        DIRECT = "direct", "Direct"
        PHONE = "phone", "Inbound call"

    # Contact
    full_name = models.CharField(max_length=120)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=32, db_index=True)
    # Trip
    origin = models.CharField(max_length=100, blank=True, help_text="As typed: city or airport")
    destination = models.CharField(max_length=100, blank=True, help_text="As typed: city or airport")
    depart_date = models.DateField(null=True, blank=True)
    return_date = models.DateField(null=True, blank=True)
    passengers = models.PositiveSmallIntegerField(default=1)
    cabin = models.CharField(max_length=20, default="ECONOMY")
    notes = models.TextField(blank=True)
    # Attribution — lets SEO/marketing see which pages & campaigns bring *revenue*, not just clicks
    source = models.CharField(max_length=16, choices=Source.choices, default=Source.DIRECT, db_index=True)
    utm_source = models.CharField(max_length=100, blank=True)
    utm_medium = models.CharField(max_length=100, blank=True)
    utm_campaign = models.CharField(max_length=150, blank=True)
    landing_page = models.CharField(max_length=300, blank=True)
    # Compliance: explicit consent to be called/texted (TCPA for US customers)
    contact_consent = models.BooleanField(default=False)
    # Workflow
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.NEW, db_index=True)
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="leads"
    )
    sla_due_at = models.DateTimeField(null=True, blank=True)
    first_contacted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["assigned_to", "status"]), models.Index(fields=["source", "created_at"])]

    def __str__(self):
        return f"{self.full_name} {self.origin}->{self.destination}"

    @property
    def sla_breached(self) -> bool:
        return bool(self.status == self.Status.NEW and self.sla_due_at and timezone.now() > self.sla_due_at)


class LeadActivity(models.Model):
    class Kind(models.TextChoices):
        CREATED = "created"
        ASSIGNED = "assigned"
        STATUS = "status"
        NOTE = "note"
        CALL = "call"
        QUOTE = "quote"
        DUPLICATE = "duplicate"

    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="activities")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    kind = models.CharField(max_length=16, choices=Kind.choices)
    message = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]
