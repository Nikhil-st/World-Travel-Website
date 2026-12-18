import secrets
from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils.text import slugify

from .validators import RandomFilename, validate_destination_photo

DEFAULT_INCLUSIONS = ["Hotel stay with daily breakfast", "Return airport transfers", "Sightseeing as listed in the highlights",
                      "A dedicated travel specialist, reachable 24/7"]
DEFAULT_EXCLUSIONS = ["Flights (quoted separately)", "Visa fees", "Travel insurance", "Lunches, dinners and personal expenses"]


class TravelDestination(models.Model):
    """A holiday destination shown on the website, managed by staff in admin."""

    class Category(models.TextChoices):
        BEACH = "beach", "Beach & islands"
        CITY = "city", "City break"
        MOUNTAIN = "mountain", "Mountains & nature"
        HERITAGE = "heritage", "Culture & heritage"
        ADVENTURE = "adventure", "Adventure"

    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True, blank=True)
    country = models.CharField(max_length=80)
    region = models.CharField(max_length=60, help_text="e.g. Europe, India, Middle East, Asia, Americas")
    category = models.CharField(max_length=20, choices=Category.choices, db_index=True)
    tagline = models.CharField(max_length=160)
    description = models.TextField()
    highlights = models.JSONField(default=list, blank=True, help_text='List of short strings, e.g. ["Eiffel Tower", "Seine cruise"]')
    best_time = models.CharField("best time to visit", max_length=120, blank=True)
    duration_days = models.PositiveSmallIntegerField(default=5, validators=[MinValueValidator(1), MaxValueValidator(60)])
    price_from = models.DecimalField(max_digits=10, decimal_places=2, help_text="Package price per person")
    currency = models.CharField(max_length=3, default="USD")
    nearest_airport = models.CharField(max_length=100, blank=True, help_text="City or airport, used for flight search")
    image = models.ImageField(upload_to=RandomFilename("destinations"), blank=True,
                              validators=[validate_destination_photo],
                              help_text="JPEG, PNG or WebP, at least 800×450px, up to 5 MB")
    image_url = models.URLField(blank=True, help_text="Alternative to uploading: link to a hosted photo")
    image_alt = models.CharField(max_length=150, blank=True, help_text="Describe the photo for screen readers and image search")
    inclusions = models.JSONField(default=list, blank=True, help_text="What the package includes. Leave empty for the standard list.")
    exclusions = models.JSONField(default=list, blank=True, help_text="What it doesn't include. Leave empty for the standard list.")
    featured = models.BooleanField(default=False, help_text="Show on the home page")
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "name"]
        indexes = [models.Index(fields=["is_active", "featured"]), models.Index(fields=["region"])]

    def __str__(self):
        return f"{self.name}, {self.country}"

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name)[:120] or "destination"
            slug, n = base, 2
            while TravelDestination.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug, n = f"{base}-{n}", n + 1
            self.slug = slug
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("destination-detail", args=[self.slug])

    @property
    def photo_url(self) -> str:
        return self.image.url if self.image else self.image_url

    @property
    def included(self) -> list:
        return self.inclusions or DEFAULT_INCLUSIONS

    @property
    def excluded(self) -> list:
        return self.exclusions or DEFAULT_EXCLUSIONS

    @property
    def art_hue(self) -> int:
        """Small colour shift so illustrated cards of the same type don't look identical."""
        return (self.pk or 0) * 23 % 36 - 18


def make_booking_reference() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I confusion on the phone
    return "TB-" + "".join(secrets.choice(alphabet) for _ in range(6))


class TravelBooking(models.Model):
    """A booking request made on the website."""

    class Status(models.TextChoices):
        RECEIVED = "received", "Received"
        CONFIRMED = "confirmed", "Confirmed"
        CANCEL_REQUESTED = "cancel_requested", "Cancellation requested"
        CANCELLED = "cancelled", "Cancelled"

    reference = models.CharField(max_length=12, unique=True, default=make_booking_reference, editable=False)
    full_name = models.CharField(max_length=120)
    email = models.EmailField(db_index=True)
    phone = models.CharField(max_length=32, blank=True)
    destination = models.ForeignKey(TravelDestination, on_delete=models.PROTECT, related_name="bookings")
    # Snapshot so the record stays accurate if the destination is renamed or repriced later
    destination_name = models.CharField(max_length=210, editable=False)
    travel_date = models.DateField(db_index=True)
    travellers = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1), MaxValueValidator(20)])
    special_requests = models.TextField(blank=True, max_length=1000)
    price_per_person = models.DecimalField(max_digits=10, decimal_places=2, editable=False)
    estimated_total = models.DecimalField(max_digits=12, decimal_places=2, editable=False)
    currency = models.CharField(max_length=3, default="USD", editable=False)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.RECEIVED, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.reference} · {self.full_name} · {self.destination_name}"

    def save(self, *args, **kwargs):
        if not self.destination_name:
            self.destination_name = str(self.destination)
        if self.price_per_person is None:
            self.price_per_person = self.destination.price_from
            self.currency = self.destination.currency
        self.estimated_total = (self.price_per_person or Decimal("0")) * self.travellers
        super().save(*args, **kwargs)

    @property
    def can_request_cancellation(self) -> bool:
        from datetime import date

        return self.status in {self.Status.RECEIVED, self.Status.CONFIRMED} and self.travel_date >= date.today()


class BookingStatusChange(models.Model):
    """Append-only history: who changed what, when, and why."""

    booking = models.ForeignKey(TravelBooking, on_delete=models.CASCADE, related_name="history")
    from_status = models.CharField(max_length=20, blank=True)
    to_status = models.CharField(max_length=20)
    changed_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL,
                                   help_text="Empty when the customer or the system made the change")
    actor_label = models.CharField(max_length=60, default="System")
    note = models.TextField(blank=True, max_length=1000)
    customer_notified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def get_to_status_display(self):
        return TravelBooking.Status(self.to_status).label


class BookingNote(models.Model):
    """Internal staff notes. Never shown to the customer."""

    booking = models.ForeignKey(TravelBooking, on_delete=models.CASCADE, related_name="notes")
    author = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL)
    text = models.TextField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]


class EmailLog(models.Model):
    """Every customer email we send, so staff can see exactly what a customer received."""

    to = models.EmailField()
    subject = models.CharField(max_length=200)
    body_text = models.TextField()
    body_html = models.TextField(blank=True)
    booking = models.ForeignKey(TravelBooking, null=True, blank=True, on_delete=models.SET_NULL, related_name="emails")
    sent = models.BooleanField(default=True)
    error = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.subject} → {self.to}"
