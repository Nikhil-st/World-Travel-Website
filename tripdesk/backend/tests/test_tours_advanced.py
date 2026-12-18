"""Self-service, staff workflow, emails, uploads, rate limits and robustness."""
import io
from datetime import date, timedelta

import pytest
from django.core import mail
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client

from apps.accounts.models import User
from apps.tours.models import BookingNote, BookingStatusChange, EmailLog, TravelBooking, TravelDestination
from apps.tours.seed import seed_destinations
from apps.tours.services import StatusChangeNotAllowed, change_status, create_booking
from apps.tours.validators import validate_destination_photo


@pytest.fixture(autouse=True)
def _media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


@pytest.fixture
def dests(db):
    seed_destinations()
    return TravelDestination.objects.all()


@pytest.fixture
def staff(db):
    return User.objects.create_user("ops", password="x" * 12, role="admin", is_staff=True, first_name="Priya")


@pytest.fixture
def staff_client(staff):
    c = Client()
    c.force_login(staff)
    return c


@pytest.fixture
def booking(dests, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        b, _ = _make_booking(dests)
    return b


def _make_booking(dests):
    return create_booking({"full_name": "Asha Rao", "email": "asha@example.com", "phone": "",
                           "destination": dests.get(name="Goa"), "travel_date": date.today() + timedelta(days=30),
                           "travellers": 2, "special_requests": ""})


def png(w=1000, h=600, fmt="PNG"):
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (w, h), (30, 120, 200)).save(buf, fmt)
    return SimpleUploadedFile(f"photo.{fmt.lower()}", buf.getvalue(), content_type=f"image/{fmt.lower()}")


def book_form(dest, **over):
    data = {"full_name": "Asha Rao", "email": "asha@example.com", "destination": dest.pk,
            "travel_date": (date.today() + timedelta(days=30)).isoformat(), "travellers": 1, "consent": "on"}
    data.update(over)
    return data


# --- Photo uploads ---------------------------------------------------------------
def test_valid_photo_accepted_and_stored_under_random_name(dests):
    d = dests.get(name="Goa")
    d.image = png()
    d.full_clean()
    d.save()
    assert d.image.name.startswith("destinations/") and "photo" not in d.image.name
    assert d.photo_url == d.image.url


@pytest.mark.parametrize("upload,error", [
    (lambda: png(400, 300), "at least 800×450"),
    (lambda: SimpleUploadedFile("evil.jpg", b"MZ\x90\x00 not an image", content_type="image/jpeg"), "isn't a valid image"),
    (lambda: png(1000, 600, "GIF"), "aren't supported"),
])
def test_bad_photos_rejected(upload, error):
    with pytest.raises(ValidationError, match=error):
        validate_destination_photo(upload())


def test_oversized_photo_rejected():
    f = png()
    f.size = 6 * 1024 * 1024
    with pytest.raises(ValidationError, match="limit is 5 MB"):
        validate_destination_photo(f)


def test_uploaded_photo_shown_with_illustration_fallback(client, dests):
    d = dests.get(name="Goa")
    d.image = png()
    d.image_alt = "Palm-lined beach at Palolem"
    d.save()
    html = client.get(d.get_absolute_url()).content.decode()
    assert d.image.url in html and 'alt="Palm-lined beach at Palolem"' in html
    assert "onerror=" in html and "display:none" in html  # illustration takes over if the photo fails to load


def test_admin_photo_upload_end_to_end(dests, db):
    su = User.objects.create_superuser("root", "r@x.com", "x" * 12)
    c = Client()
    c.force_login(su)
    d = dests.get(name="Goa")
    url = f"/admin/tours/traveldestination/{d.pk}/change/"
    data = {k: v for k, v in c.get(url).context["adminform"].form.initial.items() if v is not None}
    data.update(highlights='["Beaches"]', inclusions="[]", exclusions="[]", image=png())
    r = c.post(url, data)
    assert r.status_code == 302, r.context["adminform"].form.errors if r.context else r
    d.refresh_from_db()
    assert d.image


def test_default_inclusions_shown(client, dests):
    html = client.get(dests.get(name="Bali").get_absolute_url()).content.decode()
    assert "Hotel stay with daily breakfast" in html and "Visa fees" in html


# --- Live suggestions API --------------------------------------------------------
def test_suggestion_api_returns_links_and_prices(api, dests):
    rows = api.get("/api/v1/destinations/", {"q": "ba"}).json()["results"]
    bali = next(r for r in rows if r["name"] == "Bali")
    assert bali["url"] == "/destinations/bali/" and bali["price_from"] == "899.00"


@pytest.mark.parametrize("q,first", [("ke", "Kerala Backwaters"), ("par", "Paris"), ("swi", "Swiss Alps"), ("dub", "Dubai")])
def test_best_match_comes_first(api, dests, q, first):
    assert api.get("/api/v1/destinations/", {"q": q}).json()["results"][0]["name"] == first


def test_suggestion_api_has_its_own_generous_throttle():
    from apps.tours.views import DestinationListAPI

    assert DestinationListAPI.throttle_scope == "suggest"


# --- Find my booking -------------------------------------------------------------
def test_find_booking_with_reference_and_email(booking):
    c = Client()
    r = c.post("/my-booking/", {"reference": booking.reference.lower().replace("tb-", ""), "email": "ASHA@example.com"})
    assert r.status_code == 302 and r["Location"] == f"/book/confirmation/{booking.reference}/"
    assert booking.reference in c.get(r["Location"]).content.decode()


def test_find_booking_wrong_email_reveals_nothing(booking):
    r = Client().post("/my-booking/", {"reference": booking.reference, "email": "someone@else.com"})
    html = r.content.decode()
    assert r.status_code == 200 and "find a booking with that reference" in html and booking.full_name not in html


def test_find_booking_rate_limited(booking):
    cache.clear()
    c = Client()
    for _ in range(10):
        c.post("/my-booking/", {"reference": "TB-ZZZZZZ", "email": "x@y.com"})
    r = c.post("/my-booking/", {"reference": booking.reference, "email": "asha@example.com"})
    assert r.status_code == 200 and "Too many attempts" in r.content.decode()


# --- Customer cancellation request --------------------------------------------------
def test_customer_can_request_cancellation(dests, django_capture_on_commit_callbacks):
    c = Client()
    c.post("/book/", book_form(dests.get(name="Bali")))
    b = TravelBooking.objects.get()
    with django_capture_on_commit_callbacks(execute=True):
        r = c.post(f"/book/{b.reference}/cancel-request/", {"reason": "Dates changed"})
    b.refresh_from_db()
    assert r.status_code == 302 and b.status == "cancel_requested"
    h = b.history.first()
    assert h.actor_label == "Customer" and h.note == "Dates changed"
    assert EmailLog.objects.filter(booking=b, subject__startswith="Cancellation request received").exists()


def test_cancellation_needs_ownership(booking):
    assert Client().post(f"/book/{booking.reference}/cancel-request/").status_code == 404


def test_past_trip_cannot_be_cancelled_online(booking):
    TravelBooking.objects.filter(pk=booking.pk).update(travel_date=date.today() - timedelta(days=1))
    booking.refresh_from_db()
    assert not booking.can_request_cancellation


# --- Staff workflow ---------------------------------------------------------------
def test_staff_detail_page_shows_everything(staff_client, booking):
    BookingNote.objects.create(booking=booking, text="VIP guest")
    html = staff_client.get(f"/manage/bookings/{booking.reference}/").content.decode()
    assert booking.reference in html and "VIP guest" in html and "Booked on the website" in html
    assert "Booking received" in html  # the confirmation email is listed


def test_confirming_emails_customer_with_note_and_records_history(staff_client, booking, staff, django_capture_on_commit_callbacks):
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        staff_client.post(f"/manage/bookings/{booking.reference}/status/",
                          {"status": "confirmed", "note": "Sea-view room secured", "notify": "on"})
    booking.refresh_from_db()
    assert booking.status == "confirmed"
    msg = mail.outbox[-1]
    assert msg.subject == f"Booking confirmed: {booking.reference}" and "Sea-view room secured" in msg.body
    assert "Sea-view room secured" in msg.alternatives[0][0]  # HTML part
    h = booking.history.first()
    assert h.changed_by == staff and h.actor_label == "Priya" and h.customer_notified


def test_status_change_without_notification(staff_client, booking, django_capture_on_commit_callbacks):
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        staff_client.post(f"/manage/bookings/{booking.reference}/status/", {"status": "confirmed"})
    assert mail.outbox == [] and not booking.history.first().customer_notified


def test_invalid_status_moves_blocked(booking):
    change_status(booking, "cancelled")
    with pytest.raises(StatusChangeNotAllowed):
        change_status(booking, "confirmed")  # a cancelled booking must be reopened first


def test_status_form_offers_only_allowed_moves(staff_client, booking):
    form = staff_client.get(f"/manage/bookings/{booking.reference}/").context["status_form"]
    assert {v for v, _ in form.fields["status"].choices} == {"confirmed", "cancelled"}


def test_staff_can_add_internal_note(staff_client, booking, staff):
    staff_client.post(f"/manage/bookings/{booking.reference}/notes/", {"text": "Called, no answer"})
    n = BookingNote.objects.get()
    assert n.author == staff and n.text == "Called, no answer"


def test_internal_notes_never_shown_to_customer(dests):
    c = Client()
    c.post("/book/", book_form(dests.first()))
    b = TravelBooking.objects.get()
    BookingNote.objects.create(booking=b, text="Secret internal remark")
    assert "Secret internal remark" not in c.get(f"/book/confirmation/{b.reference}/").content.decode()


def test_status_update_next_param_cannot_redirect_offsite(staff_client, booking):
    r = staff_client.post(f"/manage/bookings/{booking.reference}/status/", {"status": "confirmed", "next": "https://evil.example/"})
    assert r["Location"] == "/manage/bookings/"


def test_email_preview_is_staff_only_and_sandboxed(staff_client, booking):
    e = EmailLog.objects.get(booking=booking)
    assert Client().get(f"/manage/emails/{e.pk}/").status_code == 302
    r = staff_client.get(f"/manage/emails/{e.pk}/")
    assert r.status_code == 200 and booking.reference.encode() in r.content
    assert "sandbox" in r["Content-Security-Policy"]


def test_admin_bulk_confirm_goes_through_the_workflow(booking, staff, django_capture_on_commit_callbacks):
    su = User.objects.create_superuser("root", "r@x.com", "x" * 12)
    c = Client()
    c.force_login(su)
    with django_capture_on_commit_callbacks(execute=True):
        c.post("/admin/tours/travelbooking/", {"action": "mark_confirmed", "_selected_action": [booking.pk]})
    booking.refresh_from_db()
    assert booking.status == "confirmed"
    assert BookingStatusChange.objects.filter(booking=booking, to_status="confirmed").exists()
    assert EmailLog.objects.filter(booking=booking, subject__startswith="Booking confirmed").exists()


def test_weekly_trend_counts_this_week(staff_client, booking):
    trend = staff_client.get("/manage/bookings/").context["trend"]
    assert len(trend) == 8 and trend[-1]["count"] >= 1 and trend[-1]["pct"] == 100


# --- Rate limiting & robustness ---------------------------------------------------
def test_booking_form_rate_limited(dests):
    cache.clear()
    c = Client()
    for i in range(10):
        c.post("/book/", book_form(dests.first(), email=f"user{i}@example.com"))
    r = c.post("/book/", book_form(dests.first(), email="late@example.com"))
    assert "Too many booking attempts" in r.content.decode()
    assert not TravelBooking.objects.filter(email="late@example.com").exists()


def test_client_ip_trusts_forwarded_header_only_behind_proxy(rf, settings):
    from apps.tours.ratelimit import client_ip

    req = rf.get("/", HTTP_X_FORWARDED_FOR="6.6.6.6, 203.0.113.9", REMOTE_ADDR="10.0.0.2")
    settings.NUM_PROXIES = 0
    assert client_ip(req) == "10.0.0.2"  # header ignored: anyone can forge it
    settings.NUM_PROXIES = 1
    assert client_ip(req) == "203.0.113.9"  # the address our Nginx saw


def test_email_failure_never_loses_booking(dests, monkeypatch, django_capture_on_commit_callbacks):
    def boom(*a, **k):
        raise ConnectionError("SMTP down")

    monkeypatch.setattr("django.core.mail.EmailMultiAlternatives.send", boom)
    with django_capture_on_commit_callbacks(execute=True):
        r = Client().post("/book/", book_form(dests.first()))
    assert r.status_code == 302 and TravelBooking.objects.count() == 1
    log = EmailLog.objects.get()
    assert not log.sent and "SMTP down" in log.error


def test_custom_404_page(client, settings, dests):
    settings.DEBUG = False
    r = client.get("/destinations/no-such-place/")
    assert r.status_code == 404 and "flown off course" in r.content.decode()


def test_pages_work_offline_no_external_fonts(client, dests):
    html = client.get("/").content.decode()
    assert "fonts.googleapis" not in html and "/static/fonts/fonts.css" in html
