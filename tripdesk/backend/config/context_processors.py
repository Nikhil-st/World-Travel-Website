from django.conf import settings


def site(request):
    from apps.travel.locations import location_suggestions

    return {
        "place_suggestions": location_suggestions(),
        "SITE_NAME": settings.SITE_NAME,
        "SITE_URL": settings.SITE_URL,
        "SUPPORT_PHONE": settings.SUPPORT_PHONE,
        "SUPPORT_EMAIL": settings.SUPPORT_EMAIL,
    }
