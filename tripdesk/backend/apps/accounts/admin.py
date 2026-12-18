from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class TripDeskUserAdmin(UserAdmin):
    list_display = ("username", "email", "role", "accepting_leads", "is_active")
    list_filter = ("role", "accepting_leads", "is_active")
    fieldsets = UserAdmin.fieldsets + (("TripDesk", {"fields": ("role", "phone", "accepting_leads")}),)
