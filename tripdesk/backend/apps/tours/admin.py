
from django.contrib import admin, messages
from django.utils.html import format_html

from .models import BookingNote, BookingStatusChange, EmailLog, TravelBooking, TravelDestination
from .services import StatusChangeNotAllowed, change_status


class HistoryInline(admin.TabularInline):
    model = BookingStatusChange
    extra = 0
    can_delete = False
    fields = ("created_at", "from_status", "to_status", "actor_label", "note", "customer_notified")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


class NoteInline(admin.TabularInline):
    model = BookingNote
    extra = 0
    fields = ("text", "author", "created_at")
    readonly_fields = ("author", "created_at")


@admin.register(EmailLog)
class EmailLogAdmin(admin.ModelAdmin):
    list_display = ("subject", "to", "sent", "created_at")
    list_filter = ("sent",)
    search_fields = ("to", "subject", "booking__reference")
    readonly_fields = ("to", "subject", "booking", "sent", "error", "created_at", "preview", "body_text")
    exclude = ("body_html",)

    @admin.display(description="Email as the customer saw it")
    def preview(self, obj):
        from django.urls import reverse

        style = "width:100%;max-width:680px;height:620px;border:1px solid #ddd;border-radius:8px"
        return format_html('<iframe src="{}" sandbox style="{}"></iframe>', reverse("email-preview", args=[obj.pk]), style)

    def has_add_permission(self, request):
        return False


@admin.register(TravelDestination)
class TravelDestinationAdmin(admin.ModelAdmin):
    list_display = ("thumb", "name", "country", "region", "category", "price_from", "duration_days", "featured", "is_active", "booking_count")
    list_display_links = ("thumb", "name")
    readonly_fields = ("photo_preview",)
    fieldsets = (
        (None, {"fields": ("name", "slug", "country", "region", "category", "tagline", "description", "highlights")}),
        ("Package", {"fields": ("price_from", "currency", "duration_days", "best_time", "nearest_airport", "inclusions", "exclusions")}),
        ("Photo", {"fields": ("image", "photo_preview", "image_url", "image_alt")}),
        ("Visibility", {"fields": ("featured", "is_active", "sort_order")}),
    )

    @admin.display(description="")
    def thumb(self, obj):
        if obj.photo_url:
            return format_html('<img src="{}" alt="" style="width:64px;height:40px;object-fit:cover;border-radius:4px">', obj.photo_url)
        return "—"

    @admin.display(description="Current photo")
    def photo_preview(self, obj):
        if obj.photo_url:
            return format_html('<img src="{}" alt="" style="max-width:420px;border-radius:8px">', obj.photo_url)
        return "No photo yet: the site shows an illustration for this destination's trip type."
    list_editable = ("featured", "is_active")
    list_filter = ("region", "category", "featured", "is_active")
    search_fields = ("name", "country", "region", "tagline")
    prepopulated_fields = {"slug": ("name",)}

    @admin.display(description="Bookings")
    def booking_count(self, obj):
        return obj.bookings.count()


def _bulk_status(modeladmin, request, queryset, status):
    done, skipped = 0, 0
    for booking in queryset:
        try:
            change_status(booking, status, by=request.user, note="Bulk update from admin")
            done += 1
        except StatusChangeNotAllowed:
            skipped += 1
    msg = f"{done} booking(s) updated."
    if skipped:
        msg += f" {skipped} skipped because that status change isn't allowed."
    modeladmin.message_user(request, msg, messages.SUCCESS if not skipped else messages.WARNING)


@admin.action(description="Mark selected as confirmed (emails customers)")
def mark_confirmed(modeladmin, request, queryset):
    _bulk_status(modeladmin, request, queryset, TravelBooking.Status.CONFIRMED)


@admin.action(description="Mark selected as cancelled (emails customers)")
def mark_cancelled(modeladmin, request, queryset):
    _bulk_status(modeladmin, request, queryset, TravelBooking.Status.CANCELLED)


@admin.action(description="Export selected to CSV")
def export_csv(modeladmin, request, queryset):
    from .views import _csv

    return _csv(queryset)


@admin.register(TravelBooking)
class TravelBookingAdmin(admin.ModelAdmin):
    list_display = ("reference", "full_name", "email", "destination_name", "travel_date", "travellers",
                    "estimated_total", "status_badge", "created_at")
    list_filter = ("status", "travel_date", "destination__region", "destination")
    search_fields = ("reference", "full_name", "email", "phone", "destination_name")
    date_hierarchy = "travel_date"
    readonly_fields = ("reference", "status", "destination_name", "price_per_person", "estimated_total", "currency",
                       "created_at", "updated_at")
    actions = [mark_confirmed, mark_cancelled, export_csv]
    inlines = [HistoryInline, NoteInline]

    def save_formset(self, request, form, formset, change):
        for obj in formset.save(commit=False):
            if isinstance(obj, BookingNote) and not obj.author_id:
                obj.author = request.user
            obj.save()
        formset.save_m2m()
    list_per_page = 50

    @admin.display(description="Status", ordering="status")
    def status_badge(self, obj):
        colour = {"received": "#b45309", "confirmed": "#15803d", "cancel_requested": "#c3301f", "cancelled": "#6b7280"}[obj.status]
        return format_html('<b style="color:{}">{}</b>', colour, obj.get_status_display())
