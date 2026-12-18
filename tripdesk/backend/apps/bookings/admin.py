from django.contrib import admin

from .models import Booking, BookingEvent, Passenger, Payment, WebhookEvent


class PassengerInline(admin.TabularInline):
    model = Passenger
    extra = 0


class EventInline(admin.TabularInline):
    model = BookingEvent
    extra = 0
    readonly_fields = ("from_status", "to_status", "actor", "meta", "created_at")
    can_delete = False


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ("reference", "status", "total", "currency", "agent", "pnr", "created_at")
    list_filter = ("status", "provider")
    search_fields = ("reference", "pnr", "contact_email", "contact_phone")
    readonly_fields = ("reference", "offer_snapshot", "status")
    inlines = [PassengerInline, EventInline]


admin.site.register(Payment)
admin.site.register(WebhookEvent)
