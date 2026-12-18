from django.core.management.base import BaseCommand

from apps.bookings.services import expire_stale_holds


class Command(BaseCommand):
    help = "Expire unpaid fare holds (schedule every minute via cron / Celery beat)."

    def handle(self, *args, **opts):
        self.stdout.write(f"Expired {expire_stale_holds()} booking(s)")
