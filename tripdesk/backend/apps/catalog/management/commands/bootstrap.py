from django.core.management import call_command
from django.core.management.base import BaseCommand

from apps.accounts.models import User


class Command(BaseCommand):
    help = "Production start-up: apply migrations, then seed demo data once (only into an empty database)."

    def add_arguments(self, parser):
        parser.add_argument("--seed", action="store_true", help="Seed demo data if no users exist yet.")

    def handle(self, *args, seed=False, **opts):
        call_command("migrate", interactive=False)
        if seed and not User.objects.exists():
            self.stdout.write("Empty database: seeding demo data…")
            call_command("seed_demo")
        elif seed:
            self.stdout.write("Users already exist: skipping demo seed (passwords untouched).")
