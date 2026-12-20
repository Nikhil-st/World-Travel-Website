from django.core.management import call_command
from django.core.management.base import BaseCommand

from apps.accounts.models import User


class Command(BaseCommand):
    help = "Production start-up: apply migrations, then seed demo data once (only into an empty database)."

    def add_arguments(self, parser):
        parser.add_argument("--seed", action="store_true", help="Seed demo data if no users exist yet.")

    def handle(self, *args, seed=False, **opts):
        call_command("migrate", interactive=False)
        self._refresh_content()
        if seed and not User.objects.exists():
            self.stdout.write("Empty database: seeding demo data…")
            call_command("seed_demo")
        elif seed:
            self.stdout.write("Users already exist: skipping demo seed (passwords untouched).")

    def _refresh_content(self):
        """Idempotent content fixes for databases seeded by an older release."""
        from apps.catalog.management.commands.seed_demo import GENERIC_FAQS
        from apps.catalog.models import Destination, RouteLanding
        from apps.tours.photos import apply_demo_photos

        n = apply_demo_photos()
        if n:
            self.stdout.write(f"Added photos to {n} destinations.")
        from apps.tours.models import TravelDestination

        # 8 featured cards fill the home grid evenly (older demo data featured 7)
        featured = TravelDestination.objects.filter(is_active=True, featured=True)
        if featured.count() == 7:
            TravelDestination.objects.filter(slug="goa", featured=False).update(featured=True)
        old_q = "Is World Travel an airline?"
        for model in (RouteLanding, Destination):
            for page in model.objects.all():
                if any(f.get("q") == old_q for f in page.faqs or []):
                    page.faqs = [GENERIC_FAQS[2] if f.get("q") == old_q else f for f in page.faqs]
                    page.save(update_fields=["faqs"])
