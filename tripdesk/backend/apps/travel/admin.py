from django.contrib import admin

from .models import MarkupRule


@admin.register(MarkupRule)
class MarkupRuleAdmin(admin.ModelAdmin):
    list_display = ("name", "origin", "destination", "carrier", "cabin", "markup_percent",
                    "markup_fixed", "service_fee_per_pax", "priority", "active")
    list_editable = ("priority", "active")
    list_filter = ("active", "cabin")
