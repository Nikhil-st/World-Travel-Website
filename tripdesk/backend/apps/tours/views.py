import csv
from datetime import date, timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncWeek
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.html import escape
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST
from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers
from rest_framework.permissions import AllowAny
from rest_framework.throttling import ScopedRateThrottle

from apps.accounts.permissions import IsAdminRole
from apps.catalog import seo
from apps.catalog.models import RouteLanding

from . import photos
from .forms import BookingForm, FindBookingForm, NoteForm, SearchForm, StatusForm
from .models import BookingNote, EmailLog, TravelBooking, TravelDestination
from .ratelimit import too_many
from .services import (
    ALLOWED_STATUS_CHANGES,
    StatusChangeNotAllowed,
    change_status,
    create_booking,
    find_booking,
    request_cancellation,
    search_destinations,
)

SESSION_KEY = "tour_bookings"


def _regions():
    return list(TravelDestination.objects.filter(is_active=True).values_list("region", flat=True).distinct().order_by("region"))


def _names():
    return list(TravelDestination.objects.filter(is_active=True).values_list("name", flat=True).order_by("name"))


def home(request):
    featured = TravelDestination.objects.filter(is_active=True, featured=True)[:8]
    return render(request, "tours/home.html", {
        "featured": featured,
        "regions": _regions(),
        "dest_names": _names(),
        "categories": TravelDestination.Category.choices,
        "routes": RouteLanding.objects.filter(published=True).select_related("origin", "destination")[:8],
        "search_form": SearchForm(),
        "category_photos": photos.CATEGORY_PHOTOS,
        "service_photos": photos.SERVICE_PHOTOS,
        "hero_photo": photos.HERO,
        "destination_count": TravelDestination.objects.filter(is_active=True).count(),
        "meta": seo.meta(f"{settings.SITE_NAME}: Flights, Holidays & Tours Booked by Real Travel Experts",
                         "Flights, holidays, hotels and cruises planned by real travel specialists, 24/7. "
                         "Search destinations and book online in minutes.", "/"),
        "jsonld": seo.render_jsonld(seo.organization()),
    })


def destination_list(request):
    params = request.GET.copy()
    params["q"] = " ".join(params.get("q", "").split())[:100]  # long input is trimmed, never rejected
    form = SearchForm(params)
    data = form.cleaned_data if form.is_valid() else {"q": params["q"]}
    qs = search_destinations(data.get("q", ""), data.get("region", ""), data.get("category", ""),
                             data.get("max_price"), data.get("sort", ""))
    page = Paginator(qs, 9).get_page(request.GET.get("page"))
    keep = request.GET.copy()
    keep.pop("page", None)
    q = data.get("q", "")
    return render(request, "tours/destination_list.html", {
        "page": page, "form": form, "q": q, "total": page.paginator.count,
        "regions": _regions(), "dest_names": _names(), "querystring": keep.urlencode(),
        "suggestions": TravelDestination.objects.filter(is_active=True, featured=True)[:4] if not page.paginator.count else [],
        "meta": seo.meta(f"Search results for {q}" if q else "All destinations: holiday packages",
                         "Search holiday destinations by name, country, region or type of trip.", "/destinations/"),
        "robots_noindex": bool(q),  # don't let search-result pages get indexed
        "crumbs": [("Home", "/"), ("Destinations", "/destinations/")],
    })


def destination_detail(request, slug):
    d = get_object_or_404(TravelDestination, slug=slug, is_active=True)
    form = BookingForm(initial={"destination": d})
    related = TravelDestination.objects.filter(is_active=True).filter(Q(region=d.region) | Q(category=d.category)).exclude(pk=d.pk)[:3]
    crumbs = [("Home", "/"), ("Destinations", "/destinations/"), (d.name, d.get_absolute_url())]
    trip = {
        "@context": "https://schema.org", "@type": "TouristTrip", "name": f"{d.name} holiday",
        "description": d.tagline, "touristType": d.get_category_display(),
        "offers": {"@type": "Offer", "price": str(d.price_from), "priceCurrency": d.currency,
                   "availability": "https://schema.org/InStock"},
    }
    return render(request, "tours/destination_detail.html", {
        "d": d, "form": form, "related": related, "crumbs": crumbs,
        "meta": seo.meta(f"{d.name} Holiday Packages from {d.currency} {d.price_from:,.0f}"[:60], d.tagline, d.get_absolute_url()),
        "jsonld": seo.render_jsonld(seo.organization(), seo.breadcrumbs(crumbs), trip),
    })


def book(request):
    if request.method == "POST":
        form = BookingForm(request.POST)
        if too_many(request, "book", limit=10, window_seconds=3600):
            form.is_valid()
            form.add_error(None, "Too many booking attempts from your connection. Please wait a while or call us.")
        elif form.is_valid():
            data = dict(form.cleaned_data)
            data.pop("consent", None)
            if data.pop("website", ""):  # bot filled the hidden field: pretend success, save nothing
                return redirect("destination-list")
            booking, _ = create_booking(data)
            _remember(request, booking.reference)
            return redirect("booking-confirmation", reference=booking.reference)  # Post/Redirect/Get: refresh can't resubmit
    else:
        initial = {}
        if slug := request.GET.get("destination"):
            initial["destination"] = TravelDestination.objects.filter(slug=slug, is_active=True).first()
        form = BookingForm(initial=initial)
    return render(request, "tours/book.html", {
        "form": form, "crumbs": [("Home", "/"), ("Book a trip", "/book/")],
        "meta": seo.meta("Book your trip", f"Book a holiday with {settings.SITE_NAME} in a few steps.", "/book/"),
    })


def _remember(request, reference):
    """Let this browser session view the booking (confirmation page, cancellation)."""
    refs = request.session.get(SESSION_KEY, [])
    if reference not in refs:
        request.session[SESSION_KEY] = (refs + [reference])[-20:]


def _owns(request, reference) -> bool:
    return reference in request.session.get(SESSION_KEY, []) or request.user.is_staff


def my_booking(request):
    """Find a booking with reference + email. Rate-limited so references can't be guessed."""
    form = FindBookingForm(request.POST or None, initial={"reference": request.GET.get("ref", "")})
    if request.method == "POST":
        if too_many(request, "lookup", limit=10, window_seconds=900):
            form.is_valid()
            form.add_error(None, "Too many attempts. Please wait 15 minutes or call us.")
        elif form.is_valid():
            booking = find_booking(form.cleaned_data["reference"], form.cleaned_data["email"])
            if booking:
                _remember(request, booking.reference)
                return redirect("booking-confirmation", reference=booking.reference)
            # same message whether the reference or the email was wrong: don't reveal which
            form.add_error(None, "We couldn't find a booking with that reference and email. Check both and try again.")
    return render(request, "tours/my_booking.html", {
        "form": form, "robots_noindex": True, "crumbs": [("Home", "/"), ("My booking", "/my-booking/")],
        "meta": seo.meta("Find your booking", f"View or manage a {settings.SITE_NAME} booking.", "/my-booking/"),
    })


@require_POST
def cancel_request(request, reference):
    if not _owns(request, reference):
        raise Http404
    booking = get_object_or_404(TravelBooking, reference=reference)
    try:
        request_cancellation(booking, request.POST.get("reason", "").strip()[:1000])
        messages.success(request, "Your cancellation request has been sent. We'll email you within 24 hours.")
    except StatusChangeNotAllowed as exc:
        messages.error(request, str(exc))
    return redirect("booking-confirmation", reference=reference)


def confirmation(request, reference):
    """Only the person who made the booking (same browser session) or staff can see it."""
    if not _owns(request, reference):
        raise Http404
    booking = get_object_or_404(TravelBooking.objects.select_related("destination"), reference=reference)
    return render(request, "tours/confirmation.html", {"b": booking, "robots_noindex": True})


# --- Staff: view & manage all bookings -------------------------------------------
def _filtered_bookings(request):
    qs = TravelBooking.objects.select_related("destination")
    if q := request.GET.get("q", "").strip()[:100]:
        qs = qs.filter(Q(reference__icontains=q) | Q(full_name__icontains=q) | Q(email__icontains=q)
                       | Q(destination_name__icontains=q) | Q(phone__icontains=q))
    if status := request.GET.get("status"):
        qs = qs.filter(status=status)
    when = request.GET.get("when")
    if when == "upcoming":
        qs = qs.filter(travel_date__gte=date.today())
    elif when == "past":
        qs = qs.filter(travel_date__lt=date.today())
    return qs


def _weekly_trend(weeks=8):
    """Bookings per week for the last N weeks, oldest first: [{label, count, pct}]."""
    today = date.today()
    start = today - timedelta(days=today.weekday() + 7 * (weeks - 1))
    counts = {row["week"]: row["n"] for row in TravelBooking.objects.filter(created_at__date__gte=start)
              .annotate(week=TruncWeek("created_at")).values("week").annotate(n=Count("id"))}
    counts = {k.date() if hasattr(k, "date") else k: v for k, v in counts.items()}
    rows = [{"label": (start + timedelta(weeks=i)).strftime("%d %b"), "count": counts.get(start + timedelta(weeks=i), 0)}
            for i in range(weeks)]
    peak = max((r["count"] for r in rows), default=0) or 1
    for r in rows:
        r["pct"] = round(100 * r["count"] / peak)
    return rows


@staff_member_required
def manage_bookings(request):
    qs = _filtered_bookings(request)
    if request.GET.get("export") == "csv":
        return _csv(qs)
    live = ~Q(status__in=["cancelled"])
    stats = TravelBooking.objects.aggregate(
        total=Count("id"), upcoming=Count("id", filter=Q(travel_date__gte=date.today()) & live),
        received=Count("id", filter=Q(status="received")), cancel_requests=Count("id", filter=Q(status="cancel_requested")),
        travellers=Sum("travellers", filter=live), value=Sum("estimated_total", filter=live))
    top = TravelBooking.objects.filter(live).values("destination_name").annotate(n=Count("id")).order_by("-n")[:5]
    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    keep = request.GET.copy()
    keep.pop("page", None)
    return render(request, "tours/manage_bookings.html", {
        "page": page, "stats": stats, "top": top, "trend": _weekly_trend(), "statuses": TravelBooking.Status.choices,
        "querystring": keep.urlencode(), "robots_noindex": True,
    })


@staff_member_required
def booking_detail(request, reference):
    b = get_object_or_404(TravelBooking.objects.select_related("destination"), reference=reference)
    allowed = ALLOWED_STATUS_CHANGES.get(b.status, set())
    return render(request, "tours/booking_detail.html", {
        "b": b, "history": b.history.select_related("changed_by"), "notes": b.notes.select_related("author"),
        "emails": b.emails.all(), "status_form": StatusForm(allowed=allowed), "note_form": NoteForm(),
        "robots_noindex": True,
        "crumbs": [("Manage bookings", "/manage/bookings/"), (b.reference, request.path)],
    })


@staff_member_required
@require_POST
def update_booking_status(request, reference):
    booking = get_object_or_404(TravelBooking, reference=reference)
    form = StatusForm(request.POST, allowed=set(TravelBooking.Status.values))
    if form.is_valid():
        try:
            change_status(booking, form.cleaned_data["status"], by=request.user, note=form.cleaned_data["note"],
                          notify=form.cleaned_data["notify"])
            note = " Customer emailed." if form.cleaned_data["notify"] and booking.status in {"confirmed", "cancelled"} else ""
            messages.success(request, f"{booking.reference} marked {booking.get_status_display().lower()}.{note}")
        except StatusChangeNotAllowed as exc:
            messages.error(request, str(exc))
    else:
        messages.error(request, "Choose a valid status.")
    nxt = request.POST.get("next", "")
    return redirect(nxt if url_has_allowed_host_and_scheme(nxt, {request.get_host()}) else "manage-bookings")


@staff_member_required
@require_POST
def add_note(request, reference):
    booking = get_object_or_404(TravelBooking, reference=reference)
    form = NoteForm(request.POST)
    if form.is_valid():
        BookingNote.objects.create(booking=booking, author=request.user, text=form.cleaned_data["text"])
        messages.success(request, "Note added.")
    return redirect("manage-booking-detail", reference=reference)


@staff_member_required
@xframe_options_sameorigin
def email_preview(request, pk):
    """Exactly what the customer received. Served sandboxed: no scripts, no same-origin access."""
    e = get_object_or_404(EmailLog, pk=pk)
    resp = HttpResponse(e.body_html or f"<pre>{escape(e.body_text)}</pre>")
    resp["Content-Security-Policy"] = "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:"
    return resp


def _csv(qs):
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = 'attachment; filename="bookings.csv"'
    w = csv.writer(resp)
    w.writerow(["Reference", "Name", "Email", "Phone", "Destination", "Travel date", "Travellers",
                "Estimated total", "Currency", "Status", "Booked at"])
    for b in qs.iterator():
        # prefix cells that start with formula characters so spreadsheets don't execute them
        row = [b.reference, b.full_name, b.email, b.phone, b.destination_name, b.travel_date, b.travellers,
               b.estimated_total, b.currency, b.get_status_display(), b.created_at.strftime("%Y-%m-%d %H:%M")]
        w.writerow(["'" + str(c) if str(c)[:1] in "=+-@" else c for c in row])
    return resp


# --- REST API ------------------------------------------------------------------------
class DestinationSerializer(serializers.ModelSerializer):
    url = serializers.CharField(source="get_absolute_url", read_only=True)

    class Meta:
        model = TravelDestination
        fields = ["id", "name", "slug", "country", "region", "category", "tagline", "best_time",
                  "duration_days", "price_from", "currency", "featured", "url"]


class TourBookingSerializer(serializers.ModelSerializer):
    class Meta:
        model = TravelBooking
        fields = ["reference", "full_name", "email", "phone", "destination_name", "travel_date", "travellers",
                  "estimated_total", "currency", "status", "special_requests", "created_at"]


@extend_schema(summary="Search destinations (public)")
class DestinationListAPI(generics.ListAPIView):
    serializer_class = DestinationSerializer
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "suggest"
    queryset = TravelDestination.objects.none()

    def get_queryset(self):
        p = self.request.query_params
        return search_destinations(" ".join(p.get("q", "").split())[:100], p.get("region", ""), p.get("category", ""))


@extend_schema(summary="All website bookings (admin only)")
class TourBookingListAPI(generics.ListAPIView):
    serializer_class = TourBookingSerializer
    permission_classes = [IsAdminRole]
    queryset = TravelBooking.objects.none()

    def get_queryset(self):
        return _filtered_bookings(self.request)
