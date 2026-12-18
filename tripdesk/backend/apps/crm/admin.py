from django.contrib import admin

from .models import Lead, LeadActivity


class ActivityInline(admin.TabularInline):
    model = LeadActivity
    extra = 0
    readonly_fields = ("kind", "message", "actor", "created_at")


@admin.register(Lead)
class LeadAdmin(admin.ModelAdmin):
    list_display = ("id", "full_name", "phone", "origin", "destination", "source", "status", "assigned_to", "created_at")
    list_filter = ("status", "source", "assigned_to")
    search_fields = ("full_name", "phone", "email")
    inlines = [ActivityInline]
