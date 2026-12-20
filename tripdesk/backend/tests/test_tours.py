"""Travel booking website: the 6 requirements, plus the long-location-name fix."""
import csv
import io
from datetime import date, timedelta

import pytest
from django.core import mail

from apps.accounts.models import User
from apps.tours.models import TravelBooking, TravelDestination
from apps.tours.seed import seed_destinations
from apps.travel.locations import UnknownLocation, resolve_airport


@pytest.fixture
def dests(db):
    seed_destinations()
    return TravelDestination.objects.all()


@pytest.fixture
def staff_client(client, db):
    u = User.objects.create_user("ops", password="x" * 12, role="admin", is_staff=True)
    client.force_login(u)
    return client


def form_data(dest, **over):
    data = {"full_name": "Priyanka Nair", "email": "Priyanka@Example.com", "phone": "",
            "destination": dest.pk, "travel_date": (date.today() + timedelta(days=45)).isoformat(),
            "travellers": 2, "special_requests": "", "consent": "on", "website": ""}
    data.update(over)
    return data


# 1. Home page with destinations ----------------------------------------------------
def test_home_shows_featured_destinations(client, dests):
    html = client.get("/").content.decode()
    assert "Popular destinations" in html
    for d in dests.filter(featured=True):
        assert d.name in html and d.get_absolute_url() in html
    assert html.count("<h1") == 1  # one page heading
    # destination search (Task 1) is on the home page and submits to the destinations list
    assert 'action="/destinations/" method="get"' in html and 'name="q"' in html


def test_destination_detail_page(client, dests):
    d = dests.get(name="Bali")
    r = client.get(d.get_absolute_url())
    html = r.content.decode()
    assert r.status_code == 200 and "Ubud rice terraces" in html
    assert '"@type": "TouristTrip"' in html and 'name="travel_date"' in html


def test_inactive_destination_hidden(client, dests):
    d = dests.get(name="Bali")
    d.is_active = False
    d.save()
    assert client.get(d.get_absolute_url()).status_code == 404
    assert "Bali" not in client.get("/destinations/").content.decode()


# 2. Search ------------------------------------------------------------------------
@pytest.mark.parametrize("q,expected", [
    ("bali", "Bali"), ("PARIS", "Paris"), ("  swiss   alps ", "Swiss Alps"), ("india beach", "Goa"),
    ("houseboat", "Kerala Backwaters"), ("france", "Paris"), ("Middle East", "Dubai"),
])
def test_search_finds_by_name_country_region_and_words(client, dests, q, expected):
    html = client.get("/destinations/", {"q": q}).content.decode()
    assert expected in html, q


def test_place_names_match_the_place_not_descriptions(client, dests):
    names = {d.name for d in client.get("/destinations/", {"q": "india beach"}).context["page"]}
    assert names == {"Goa", "Kerala Backwaters"}  # not Bali, whose tagline mentions the "Indian Ocean"
    india = {d.country for d in client.get("/destinations/", {"q": "India"}).context["page"]}
    assert india == {"India"}


def test_search_and_filters_combine(client, dests):
    r = client.get("/destinations/", {"region": "India", "category": "heritage"})
    names = [d.name for d in r.context["page"]]
    assert names == ["Rajasthan Royal Tour"]
    cheap = client.get("/destinations/", {"max_price": 500}).context["page"]
    assert all(d.price_from <= 500 for d in cheap) and len(cheap) >= 1


def test_search_sorting(client, dests):
    prices = [d.price_from for d in client.get("/destinations/", {"sort": "price"}).context["page"]]
    assert prices == sorted(prices)


def test_search_no_results_shows_help(client, dests):
    r = client.get("/destinations/", {"q": "atlantis"})
    assert r.status_code == 200 and r.context["total"] == 0
    assert "No destinations match" in r.content.decode()


def test_long_search_query_is_trimmed_not_rejected(client, dests):
    r = client.get("/destinations/", {"q": "Kerala " + "x" * 500})
    assert r.status_code == 200 and len(r.context["q"]) <= 100


def test_search_results_not_indexed_and_xss_safe(client, dests):
    html = client.get("/destinations/", {"q": "<script>alert(1)</script>"}).content.decode()
    assert "<script>alert(1)</script>" not in html
    assert 'content="noindex,follow"' in html


def test_destination_search_api(api, dests):
    r = api.get("/api/v1/destinations/", {"q": "beach"})
    names = {d["name"] for d in r.json()["results"]}
    assert {"Bali", "Goa", "Maldives"} <= names


# 3–5. Booking form, saved to database, confirmation page -------------------------
def test_booking_saved_and_confirmation_shown(client, dests, django_capture_on_commit_callbacks):
    bali = dests.get(name="Bali")
    with django_capture_on_commit_callbacks(execute=True):
        r = client.post("/book/", form_data(bali))
    b = TravelBooking.objects.get()
    assert r.status_code == 302 and r["Location"] == f"/book/confirmation/{b.reference}/"
    assert b.full_name == "Priyanka Nair" and b.email == "priyanka@example.com"
    assert b.destination == bali and b.destination_name == "Bali, Indonesia"
    assert b.estimated_total == bali.price_from * 2 and b.status == "received"
    page = client.get(r["Location"]).content.decode()
    assert b.reference in page and "Bali, Indonesia" in page and "noindex" in page
    assert mail.outbox[0].to == ["priyanka@example.com"] and b.reference in mail.outbox[0].subject


def test_destination_prefilled_from_link(client, dests):
    r = client.get("/book/", {"destination": "goa"})
    assert r.context["form"].initial["destination"].name == "Goa"


@pytest.mark.parametrize("field,value,error", [
    ("travel_date", (date.today() - timedelta(days=1)).isoformat(), "past"),
    ("travel_date", (date.today() + timedelta(days=800)).isoformat(), "2 years"),
    ("full_name", "R2D2", "letters"),
    ("email", "not-an-email", "valid email"),
    ("travellers", 25, "less than or equal to 20"),
    ("consent", "", "tick this box"),
])
def test_booking_validation(client, dests, field, value, error):
    data = form_data(dests.first(), **{field: value})
    if value == "":
        data.pop(field)
    r = client.post("/book/", data)
    assert r.status_code == 200 and TravelBooking.objects.count() == 0
    assert error in r.content.decode()


def test_required_fields_are_exactly_name_email_destination_date(client, dests):
    r = client.post("/book/", {"consent": "on"})
    errors = r.context["form"].errors
    assert {"full_name", "email", "destination", "travel_date"} <= set(errors)
    assert "phone" not in errors and "special_requests" not in errors


def test_unicode_names_accepted(client, dests):
    client.post("/book/", form_data(dests.first(), full_name="José Müller-O'Brien"))
    assert TravelBooking.objects.get().full_name == "José Müller-O'Brien"


def test_double_submit_does_not_duplicate(client, dests):
    client.post("/book/", form_data(dests.first()))
    client.post("/book/", form_data(dests.first()))
    assert TravelBooking.objects.count() == 1


def test_honeypot_saves_nothing(client, dests):
    client.post("/book/", form_data(dests.first(), website="http://spam.example"))
    assert TravelBooking.objects.count() == 0


def test_confirmation_private_to_the_booker(client, dests):
    client.post("/book/", form_data(dests.first()))
    ref = TravelBooking.objects.get().reference
    from django.test import Client

    assert Client().get(f"/book/confirmation/{ref}/").status_code == 404  # someone guessing references


def test_booking_with_phone_reaches_agent_queue(client, dests, django_capture_on_commit_callbacks):
    from apps.crm.models import Lead

    with django_capture_on_commit_callbacks(execute=True):
        client.post("/book/", form_data(dests.get(name="Goa"), phone="+1 555 010 2030"))
    lead = Lead.objects.get()
    assert lead.destination == "Goa (GOI)" and "TB-" in lead.notes


# 6. Admin can view all bookings --------------------------------------------------
def test_manage_page_requires_staff(client, dests):
    r = client.get("/manage/bookings/")
    assert r.status_code == 302 and "/admin/login/" in r["Location"]


def test_staff_sees_all_bookings_and_filters(staff_client, dests):
    d1, d2 = dests.get(name="Bali"), dests.get(name="Paris")
    TravelBooking.objects.create(full_name="A One", email="a@x.com", destination=d1, travel_date=date.today() + timedelta(days=5))
    TravelBooking.objects.create(full_name="B Two", email="b@x.com", destination=d2,
                                 travel_date=date.today() - timedelta(days=5), status="confirmed")
    r = staff_client.get("/manage/bookings/")
    html = r.content.decode()
    assert "A One" in html and "B Two" in html and r.context["stats"]["total"] == 2
    assert [b.full_name for b in staff_client.get("/manage/bookings/", {"q": "paris"}).context["page"]] == ["B Two"]
    assert [b.full_name for b in staff_client.get("/manage/bookings/", {"when": "upcoming"}).context["page"]] == ["A One"]
    assert [b.full_name for b in staff_client.get("/manage/bookings/", {"status": "confirmed"}).context["page"]] == ["B Two"]


def test_staff_can_update_status(staff_client, dests):
    b = TravelBooking.objects.create(full_name="A One", email="a@x.com", destination=dests.first(), travel_date=date.today())
    staff_client.post(f"/manage/bookings/{b.reference}/status/", {"status": "confirmed"})
    b.refresh_from_db()
    assert b.status == "confirmed"


def test_csv_export_is_formula_safe(staff_client, dests):
    TravelBooking.objects.create(full_name="Eve", email="e@x.com", destination=dests.first(), travel_date=date.today(),
                                 special_requests="x", phone="=HYPERLINK(\"http://evil\")")
    r = staff_client.get("/manage/bookings/", {"export": "csv"})
    rows = list(csv.reader(io.StringIO(r.content.decode())))
    assert rows[0][0] == "Reference" and rows[1][3].startswith("'=")


def test_django_admin_lists_bookings(staff_client, dests):
    u = User.objects.get(username="ops")
    u.is_superuser = True
    u.save()
    TravelBooking.objects.create(full_name="A One", email="a@x.com", destination=dests.first(), travel_date=date.today())
    assert "A One" in staff_client.get("/admin/tours/travelbooking/").content.decode()


def test_bookings_api_admin_only(api, dests, agent):
    TravelBooking.objects.create(full_name="A One", email="a@x.com", destination=dests.first(), travel_date=date.today())
    api.force_authenticate(agent)
    assert api.get("/api/v1/tour-bookings/").status_code == 403
    api.force_authenticate(User.objects.create_user("boss2", password="x" * 12, role="admin"))
    assert api.get("/api/v1/tour-bookings/").json()["count"] == 1


# Long location names (no 3-letter limit) -----------------------------------------
@pytest.mark.parametrize("text,code", [
    ("New York", "JFK"), ("new york city", "JFK"), ("Port of Spain", "POS"), ("Thiruvananthapuram", "TRV"),
    ("London (LHR)", "LHR"), ("Delhi, India", "DEL"), ("lhr", "LHR"), ("Bengaluru", "BLR"), ("  san   francisco ", "SFO"),
])
def test_city_names_resolve_to_airports(db, text, code):
    assert resolve_airport(text) == code


def test_unknown_city_gives_clear_error(db):
    with pytest.raises(UnknownLocation, match="couldn't find"):
        resolve_airport("Atlantis Underwater City")


def test_flight_search_accepts_full_city_names(api, db):
    r = api.get("/api/v1/flights/search/", {"origin": "New York", "destination": "Port of Spain",
                                            "depart_date": date.today() + timedelta(days=20)})
    assert r.status_code == 200, r.json()
    offer = r.json()["offers"][0]
    assert offer["segments"][0]["origin"] == "JFK" and offer["segments"][-1]["destination"] == "POS"


def test_long_city_route_has_realistic_times(api, db):
    r = api.get("/api/v1/flights/search/", {"origin": "New York", "destination": "Port of Spain",
                                            "depart_date": date.today() + timedelta(days=20)})
    hours = [o["duration_minutes"] / 60 for o in r.json()["offers"]]
    assert min(hours) < 6 and max(hours) < 14  # ~5h nonstop, connections via Miami/Atlanta, not via Doha


def test_flight_search_unknown_city_is_400_with_field_error(api, db):
    r = api.get("/api/v1/flights/search/", {"origin": "Gotham", "destination": "London",
                                            "depart_date": date.today() + timedelta(days=20)})
    assert r.status_code == 400 and "origin" in r.json()["error"]["details"]


def test_lead_form_stores_long_city_names(api, db):
    from apps.crm.models import Lead

    long_place = "Thiruvananthapuram International Airport, Kerala"
    r = api.post("/api/v1/public/leads/", {"full_name": "Asha K", "phone": "+91 98765 43210", "origin": long_place,
                                           "destination": "Port of Spain, Trinidad", "contact_consent": True}, format="json")
    assert r.status_code == 201, r.json()
    lead = Lead.objects.get()
    assert lead.origin == long_place and lead.destination == "Port of Spain, Trinidad"


def test_locations_autocomplete(api, db):
    res = api.get("/api/v1/locations/", {"q": "port of"}).json()["results"]
    assert "Port Of Spain (POS)" in res
