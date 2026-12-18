from django.contrib import admin

from .models import Airport, Destination, RouteLanding


@admin.register(Airport)
class AirportAdmin(admin.ModelAdmin):
    search_fields = ("iata", "city")


@admin.register(Destination)
class DestinationAdmin(admin.ModelAdmin):
    list_display = ("headline", "slug", "published", "updated_at")
    prepopulated_fields = {"slug": ("headline",)}


@admin.register(RouteLanding)
class RouteLandingAdmin(admin.ModelAdmin):
    list_display = ("__str__", "slug", "meta_title", "published", "updated_at")
    list_filter = ("published",)
