from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.catalog.models import Airport, RouteLanding
from apps.travel.models import MarkupRule


@pytest.fixture(autouse=True)
def _clean_cache(settings):
    settings.SITE_URL = "http://testserver"
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def agent(db):
    return User.objects.create_user("agent1", password="x" * 12, role="agent", last_login=None)


@pytest.fixture
def admin_user(db):
    return User.objects.create_user("boss", password="x" * 12, role="admin")


@pytest.fixture
def customer(db):
    return User.objects.create_user("cust", password="x" * 12, role="customer")


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def agent_api(agent):
    c = APIClient()
    c.force_authenticate(agent)
    return c


@pytest.fixture
def rules(db):
    return [
        MarkupRule.objects.create(name="default", markup_percent=Decimal("5"), service_fee_per_pax=Decimal("15")),
        MarkupRule.objects.create(name="biz", cabin="BUSINESS", markup_percent=Decimal("10"),
                                  service_fee_per_pax=Decimal("40"), priority=10),
    ]


@pytest.fixture
def future():
    return date.today() + timedelta(days=30)


@pytest.fixture
def route(db):
    Airport.objects.create(iata="JFK", city="New York", country="US")
    Airport.objects.create(iata="LHR", city="London", country="UK")
    return RouteLanding.objects.create(origin_id="JFK", destination_id="LHR",
                                       faqs=[{"q": "Hidden fees?", "a": "None."}])


def lead_payload(**over):
    base = {"full_name": "Maria Lopez", "phone": "(555) 123-4567", "email": "maria@example.com",
            "origin": "jfk", "destination": "lhr", "passengers": 2, "contact_consent": True,
            "utm_source": "google", "utm_medium": "organic", "landing_page": "/flights/new-york-to-london/"}
    base.update(over)
    return base
