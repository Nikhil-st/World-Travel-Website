import os
import random
from datetime import date, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.catalog.models import Airport, Destination, RouteLanding
from apps.crm.models import Lead, LeadActivity
from apps.travel.models import MarkupRule

AIRPORTS = [
    ("JFK", "New York", "United States"), ("LAX", "Los Angeles", "United States"),
    ("ORD", "Chicago", "United States"), ("MIA", "Miami", "United States"),
    ("SFO", "San Francisco", "United States"), ("DFW", "Dallas", "United States"),
    ("LHR", "London", "United Kingdom"), ("CDG", "Paris", "France"), ("DXB", "Dubai", "UAE"),
    ("DEL", "Delhi", "India"), ("CUN", "Cancun", "Mexico"), ("GEO", "Georgetown", "Guyana"),
    ("HNL", "Honolulu", "United States"), ("FCO", "Rome", "Italy"),
]
ROUTES = [("JFK", "LHR"), ("JFK", "DEL"), ("LAX", "HNL"), ("ORD", "CUN"), ("JFK", "GEO"), ("MIA", "CUN"),
          ("SFO", "DEL"), ("DFW", "LHR"), ("JFK", "CDG"), ("LAX", "DXB"), ("ORD", "FCO"), ("JFK", "DXB")]
GENERIC_FAQS = [
    {"q": "Are there any hidden fees?", "a": "No. Airfare, taxes and our service fee are itemised before you pay."},
    {"q": "Can I change or cancel my ticket?", "a": "Yes — our agents handle changes 24/7 subject to the airline's fare rules."},
    {"q": "Are you an airline?", "a": "No. We are an independent travel agency, and we book with the airlines on your behalf."},
]


class Command(BaseCommand):
    help = "Create demo users, SEO pages, pricing rules and sample leads."

    @transaction.atomic
    def handle(self, *args, **opts):
        admin, _ = User.objects.get_or_create(username="admin", defaults={"role": "admin", "is_staff": True,
                                                                          "is_superuser": True, "email": "admin@example.com"})
        # Public deployments pass their own demo passwords via env so the README defaults stay local-only.
        admin_password = os.environ.get("DEMO_ADMIN_PASSWORD") or "WorldTravel@2026"
        agent_password = os.environ.get("DEMO_AGENT_PASSWORD") or "Agent@2026pass"
        admin.set_password(admin_password)
        admin.save()
        agents = []
        for name in ("priya", "rahul", "sarah"):
            u, _ = User.objects.get_or_create(username=name, defaults={"role": "agent", "first_name": name.title()})
            u.set_password(agent_password)
            u.save()
            agents.append(u)

        for iata, city, country in AIRPORTS:
            Airport.objects.update_or_create(iata=iata, defaults={"city": city, "country": country})
        for o, d in ROUTES:
            r, _ = RouteLanding.objects.get_or_create(origin_id=o, destination_id=d)
            if not r.faqs:
                r.faqs = GENERIC_FAQS
                r.save()
        for iata, headline, best in [("LHR", "London Travel Guide", "May–September for long days"),
                                     ("DEL", "Delhi Travel Guide", "October–March, pleasant winters"),
                                     ("CUN", "Cancun Travel Guide", "December–April, dry season")]:
            Destination.objects.update_or_create(
                slug=headline.lower().replace(" ", "-"),
                defaults=dict(airport_id=iata, headline=headline, meta_title=f"{headline} — Flights & Tips"[:60],
                              meta_description=f"Plan your trip: {best}. Compare flights and book with a real agent.",
                              intro="Everything you need before booking your trip.", best_time_to_visit=best,
                              hero_alt=f"Skyline of {headline.split()[0]}", faqs=GENERIC_FAQS))

        MarkupRule.objects.get_or_create(name="Default", defaults=dict(markup_percent=Decimal("4"),
                                         service_fee_per_pax=Decimal("15"), priority=0))
        MarkupRule.objects.get_or_create(name="Business class premium", defaults=dict(cabin="BUSINESS",
                                         markup_percent=Decimal("6"), service_fee_per_pax=Decimal("35"), priority=10))
        MarkupRule.objects.get_or_create(name="VFR India promo", defaults=dict(destination="DEL",
                                         markup_percent=Decimal("2.5"), service_fee_per_pax=Decimal("10"), priority=20))

        if not Lead.objects.exists():
            rng = random.Random(7)
            names = ["Maria Lopez", "James Carter", "Anita Persaud", "Wei Chen", "Olivia Brown", "Raj Patel",
                     "Daniel Kim", "Grace Thomas", "Ahmed Khan", "Emily Davis", "Carlos Ruiz", "Sophie Martin"]
            for i in range(60):
                o, d = rng.choice(ROUTES)
                created = timezone.now() - timedelta(days=rng.randint(0, 29), minutes=rng.randint(0, 1400))
                status = rng.choices(["new", "contacted", "quoted", "won", "lost"], [2, 3, 3, 3, 2])[0]
                lead = Lead.objects.create(
                    full_name=rng.choice(names), phone=f"+1555{rng.randint(1000000, 9999999)}",
                    email=f"cust{i}@example.com", origin=o, destination=d,
                    depart_date=date.today() + timedelta(days=rng.randint(7, 90)), passengers=rng.randint(1, 4),
                    source=rng.choices(["organic", "paid", "social", "direct", "referral"], [5, 3, 1, 2, 1])[0],
                    landing_page=f"/flights/{RouteLanding.objects.get(origin_id=o, destination_id=d).slug}/",
                    contact_consent=True, status=status, assigned_to=rng.choice(agents), created_at=created,
                    sla_due_at=created + timedelta(minutes=15),
                    first_contacted_at=None if status == "new" else created + timedelta(minutes=rng.randint(2, 40)),
                )
                LeadActivity.objects.create(lead=lead, kind="created", message=f"Source: {lead.source}", created_at=created)
                LeadActivity.objects.create(lead=lead, kind="assigned", message=f"Assigned to {lead.assigned_to.username}", created_at=created)
                if lead.first_contacted_at:
                    LeadActivity.objects.create(lead=lead, actor=lead.assigned_to, kind="call",
                                                message="Spoke to customer, flexible on dates", created_at=lead.first_contacted_at)
        from apps.tours.seed import seed_bookings, seed_destinations

        seed_destinations()
        seed_bookings()
        custom = os.environ.get("DEMO_ADMIN_PASSWORD") or os.environ.get("DEMO_AGENT_PASSWORD")
        self.stdout.write(self.style.SUCCESS(
            "Seeded. Logins: admin · agents priya|rahul|sarah (passwords from DEMO_*_PASSWORD env)" if custom
            else "Seeded. Logins: admin / WorldTravel@2026 · agents priya|rahul|sarah / Agent@2026pass"))
