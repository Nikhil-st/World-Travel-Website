from django.contrib.sitemaps import Sitemap

from .models import Destination, RouteLanding


class RouteSitemap(Sitemap):
    changefreq = "daily"
    priority = 0.8
    protocol = "https"

    def items(self):
        return RouteLanding.objects.filter(published=True).order_by("slug")

    def lastmod(self, obj):
        return obj.updated_at


class DestinationSitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.7
    protocol = "https"

    def items(self):
        return Destination.objects.filter(published=True).order_by("slug")

    def lastmod(self, obj):
        return obj.updated_at


class TourSitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.9
    protocol = "https"

    def items(self):
        from apps.tours.models import TravelDestination

        return TravelDestination.objects.filter(is_active=True).order_by("slug")

    def lastmod(self, obj):
        return obj.updated_at


SITEMAPS = {"destinations": TourSitemap, "routes": RouteSitemap, "guides": DestinationSitemap}
