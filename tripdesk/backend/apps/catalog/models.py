from django.db import models
from django.urls import reverse
from django.utils.text import slugify


class Airport(models.Model):
    iata = models.CharField(max_length=3, primary_key=True)
    city = models.CharField(max_length=80)
    country = models.CharField(max_length=80)

    def __str__(self):
        return f"{self.city} ({self.iata})"


class Destination(models.Model):
    """Destination guide page — content managed by the SEO/content team in admin."""

    airport = models.ForeignKey(Airport, on_delete=models.PROTECT)
    slug = models.SlugField(unique=True)
    headline = models.CharField(max_length=120)
    meta_title = models.CharField(max_length=60, help_text="≤60 chars to avoid truncation in Google results")
    meta_description = models.CharField(max_length=160)
    intro = models.TextField()
    best_time_to_visit = models.CharField(max_length=200, blank=True)
    hero_image = models.URLField(blank=True)
    hero_alt = models.CharField(max_length=150, blank=True, help_text="Descriptive alt text (accessibility + image SEO)")
    faqs = models.JSONField(default=list, blank=True, help_text='[{"q": "...", "a": "..."}]')
    published = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.headline

    def get_absolute_url(self):
        return reverse("guide", args=[self.slug])


class RouteLanding(models.Model):
    """Programmatic SEO: one indexable landing page per high-intent route,
    e.g. /flights/new-york-to-london/ targeting "cheap flights new york to london"."""

    origin = models.ForeignKey(Airport, on_delete=models.PROTECT, related_name="routes_out")
    destination = models.ForeignKey(Airport, on_delete=models.PROTECT, related_name="routes_in")
    slug = models.SlugField(unique=True, blank=True)
    meta_title = models.CharField(max_length=60, blank=True)
    meta_description = models.CharField(max_length=160, blank=True)
    body = models.TextField(blank=True)
    faqs = models.JSONField(default=list, blank=True)
    published = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("origin", "destination")]

    def save(self, *args, **kwargs):
        o, d = self.origin.city, self.destination.city
        self.slug = self.slug or slugify(f"{o}-to-{d}")
        self.meta_title = self.meta_title or f"Cheap Flights {o} to {d} ({self.origin_id}-{self.destination_id})"[:60]
        self.meta_description = self.meta_description or (
            f"Compare fares from {o} to {d}. Book with a real travel agent 24/7 — "
            f"transparent pricing, all fees shown before you pay."
        )[:160]
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.origin_id} → {self.destination_id}"

    def get_absolute_url(self):
        return reverse("route", args=[self.slug])
