from django.conf import settings
from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.http import JsonResponse
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from apps.accounts.views import me
from apps.bookings import views as booking_views
from apps.catalog import views as catalog_views
from apps.catalog.sitemaps import SITEMAPS
from apps.crm import views as crm_views
from apps.tours import views as tour_views
from apps.travel.views import flight_search, locations

router = DefaultRouter()
router.register("leads", crm_views.LeadViewSet, basename="lead")
router.register("bookings", booking_views.BookingViewSet, basename="booking")


def showcase(request):
    """Interview demo page, served locally at /showcase/."""
    from pathlib import Path

    from django.conf import settings
    from django.http import HttpResponse

    page = Path(settings.BASE_DIR) / "templates" / "showcase.html"
    return HttpResponse(page.read_text(encoding="utf-8"))


def healthz(request):
    from django.db import connection

    connection.ensure_connection()
    return JsonResponse({"status": "ok"})


api = [
    path("auth/token/", TokenObtainPairView.as_view(), name="token"),
    path("auth/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("me/", me, name="me"),
    path("flights/search/", flight_search, name="flight-search"),
    path("locations/", locations, name="locations"),
    path("public/leads/", crm_views.public_lead, name="public-lead"),
    path("analytics/summary/", crm_views.analytics_summary, name="analytics"),
    path("payments/webhook/", booking_views.payment_webhook, name="payment-webhook"),
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
    path("destinations/", tour_views.DestinationListAPI.as_view(), name="api-destinations"),
    path("tour-bookings/", tour_views.TourBookingListAPI.as_view(), name="api-tour-bookings"),
    path("", include(router.urls)),
]

urlpatterns = [
    # Travel booking website
    path("", tour_views.home, name="home"),
    path("destinations/", tour_views.destination_list, name="destination-list"),
    path("destinations/<slug:slug>/", tour_views.destination_detail, name="destination-detail"),
    path("book/", tour_views.book, name="book"),
    path("book/confirmation/<str:reference>/", tour_views.confirmation, name="booking-confirmation"),
    path("book/<str:reference>/cancel-request/", tour_views.cancel_request, name="cancel-request"),
    path("my-booking/", tour_views.my_booking, name="my-booking"),
    path("manage/bookings/", tour_views.manage_bookings, name="manage-bookings"),
    path("manage/bookings/<str:reference>/", tour_views.booking_detail, name="manage-booking-detail"),
    path("manage/bookings/<str:reference>/status/", tour_views.update_booking_status, name="booking-status"),
    path("manage/bookings/<str:reference>/notes/", tour_views.add_note, name="booking-note"),
    path("manage/emails/<int:pk>/", tour_views.email_preview, name="email-preview"),
    # SEO flight & guide pages
    path("flights/<slug:slug>/", catalog_views.route, name="route"),
    path("guides/<slug:slug>/", catalog_views.destination, name="guide"),
    path("robots.txt", catalog_views.robots_txt),
    path("sitemap.xml", sitemap, {"sitemaps": SITEMAPS}, name="django.contrib.sitemaps.views.sitemap"),
    path("pay/mock-gateway/<str:session_id>/", booking_views.mock_gateway, name="mock-gateway"),
    path("pay/done/<str:reference>/", booking_views.pay_done, name="pay-done"),
    path("pay/<str:token>/", booking_views.pay, name="pay"),
    path("showcase/", showcase, name="showcase"),
    path("healthz", healthz),
    path("api/v1/", include(api)),
    path("admin/", admin.site.urls),
]

if settings.DEBUG:  # in production Nginx serves /media/ directly
    from django.conf.urls.static import static

    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
elif getattr(settings, "SERVE_MEDIA", False):  # single-container hosting without Nginx
    from django.urls import re_path
    from django.views.static import serve

    urlpatterns += [re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT})]
