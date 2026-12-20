"""Sample destinations and bookings for demos. Prices are illustrative, not live quotes."""
import random
from datetime import date, timedelta
from decimal import Decimal

from .models import BookingNote, BookingStatusChange, TravelBooking, TravelDestination

DESTINATIONS = [
    # name, country, region, category, price, days, airport, featured, tagline, best time, highlights, description
    ("Bali", "Indonesia", "Asia", "beach", 899, 7, "Denpasar (DPS)", True,
     "Rice terraces, temples and sunsets over the Indian Ocean.", "April to October (dry season)",
     ["Ubud rice terraces", "Uluwatu temple at sunset", "Snorkelling at Nusa Penida", "Balinese cooking class"],
     "Stay between Ubud's green hills and Seminyak's beaches. Your package includes a villa with breakfast, "
     "a private driver for two days of sightseeing and airport transfers."),
    ("Maldives", "Maldives", "Asia", "beach", 1890, 5, "Male (MLE)", True,
     "Overwater villas, coral reefs and total calm.", "November to April",
     ["Overwater villa", "House reef snorkelling", "Sandbank picnic", "Sunset dolphin cruise"],
     "A five-night island escape with seaplane or speedboat transfer, half-board meals and one excursion included."),
    ("Dubai", "United Arab Emirates", "Middle East", "city", 749, 5, "Dubai (DXB)", True,
     "Skyline views, desert dunes and world-class shopping.", "November to March",
     ["Burj Khalifa observation deck", "Desert safari with dinner", "Dubai Marina cruise", "Old Dubai souks"],
     "Four nights in a central hotel with breakfast, a desert safari and a half-day city tour."),
    ("Paris", "France", "Europe", "city", 1290, 6, "Paris (CDG)", True,
     "Cafés, museums and evenings along the Seine.", "April to June, September to October",
     ["Eiffel Tower summit", "Louvre skip-the-line", "Seine river cruise", "Day trip to Versailles"],
     "Five nights in a boutique hotel near the Latin Quarter, museum pass and a Seine dinner cruise."),
    ("Santorini", "Greece", "Europe", "beach", 1350, 6, "Santorini (JTR)", False,
     "Whitewashed villages above a volcanic caldera.", "May to October",
     ["Oia sunset", "Caldera boat trip", "Wine tasting", "Red Beach"],
     "Cave-style hotel with caldera views, breakfast daily and a sunset catamaran cruise."),
    ("Swiss Alps", "Switzerland", "Europe", "mountain", 1690, 7, "Zurich (ZRH)", True,
     "Snow peaks, lakes and scenic train rides.", "December to March for snow, June to September for hiking",
     ["Jungfraujoch", "Lake Brienz boat ride", "Glacier Express", "Lucerne old town"],
     "Six nights across Interlaken and Lucerne with a Swiss Travel Pass and Jungfraujoch excursion."),
    ("London", "United Kingdom", "Europe", "city", 1150, 5, "London (LHR)", False,
     "Royal history, theatre and lively markets.", "May to September",
     ["Tower of London", "West End show", "Borough Market", "Windsor Castle"],
     "Four nights in central London with an Oyster card, a London Pass and theatre tickets."),
    ("Rome", "Italy", "Europe", "heritage", 1190, 5, "Rome (FCO)", False,
     "Ancient ruins, Renaissance art and great food.", "April to June, September to October",
     ["Colosseum and Forum", "Vatican Museums", "Trastevere food walk", "Day trip to Florence"],
     "Four nights near Piazza Navona with guided Colosseum and Vatican tours."),
    ("New York", "United States", "Americas", "city", 1090, 5, "New York (JFK)", False,
     "Skyscrapers, Broadway and Central Park.", "April to June, September to November",
     ["Statue of Liberty", "Broadway show", "Central Park bike tour", "Top of the Rock"],
     "Four nights in Midtown with a CityPASS and a Broadway ticket."),
    ("Cancun", "Mexico", "Americas", "beach", 980, 6, "Cancun (CUN)", False,
     "Turquoise Caribbean water and Mayan ruins.", "December to April",
     ["All-inclusive resort", "Chichen Itza", "Cenote swim", "Isla Mujeres catamaran"],
     "Five nights all-inclusive in the Hotel Zone with a Chichen Itza day tour."),
    ("Kerala Backwaters", "India", "India", "beach", 549, 6, "Kochi (COK)", True,
     "Houseboats, tea hills and Ayurveda by the sea.", "September to March",
     ["Alleppey houseboat night", "Munnar tea gardens", "Kathakali show", "Ayurvedic massage"],
     "Kochi, Munnar, Alleppey and Kovalam with a private car and driver, hotels and one night on a houseboat."),
    ("Rajasthan Royal Tour", "India", "India", "heritage", 699, 8, "Jaipur (JAI)", True,
     "Palaces, forts and desert camps across Jaipur, Jodhpur and Udaipur.", "October to March",
     ["Amber Fort", "Mehrangarh Fort", "Lake Pichola boat ride", "Thar desert camp"],
     "Heritage hotels in three cities, a private car with driver and guided fort visits."),
    ("Goa", "India", "India", "beach", 399, 5, "Goa (GOI)", True,
     "Beaches, Portuguese heritage and great seafood.", "November to February",
     ["Old Goa churches", "Palolem beach", "Spice plantation", "Sunset cruise on the Mandovi"],
     "Four nights at a beach resort with breakfast, a North Goa tour and airport transfers."),
    ("Kashmir", "India", "India", "mountain", 599, 6, "Srinagar (SXR)", False,
     "Dal Lake shikaras and meadows ringed by the Himalaya.", "April to October, December to February for snow",
     ["Dal Lake shikara ride", "Gulmarg gondola", "Pahalgam valleys", "Mughal gardens"],
     "A houseboat night on Dal Lake plus hotels in Gulmarg and Pahalgam, with a private car."),
    ("Ladakh", "India", "India", "adventure", 749, 7, "Leh (IXL)", False,
     "High passes, monasteries and Pangong Lake.", "June to September",
     ["Pangong Tso", "Nubra Valley camel ride", "Khardung La pass", "Thiksey monastery"],
     "Includes acclimatisation day in Leh, permits, a private SUV and camps at Nubra and Pangong."),
    ("Bangkok & Phuket", "Thailand", "Asia", "city", 799, 7, "Bangkok (BKK)", False,
     "Street food and temples, then island beaches.", "November to February",
     ["Grand Palace", "Floating market", "Phi Phi islands", "Old Phuket town"],
     "Three nights in Bangkok and three in Phuket, with the domestic flight and island boat tour."),
    ("Singapore", "Singapore", "Asia", "city", 899, 5, "Singapore (SIN)", False,
     "Gardens, food halls and a family-friendly skyline.", "February to April is driest; good year-round",
     ["Gardens by the Bay", "Sentosa island", "Night safari", "Hawker food tour"],
     "Four nights near Marina Bay with Sentosa and Night Safari tickets."),
    ("Cape Town", "South Africa", "Africa", "adventure", 1450, 7, "Cape Town (CPT)", False,
     "Table Mountain, winelands and coastal drives.", "November to March",
     ["Table Mountain cable car", "Cape Point drive", "Boulders Beach penguins", "Stellenbosch wine tour"],
     "Six nights at the V&A Waterfront with a Cape Peninsula tour and winelands day trip."),
]


def seed_destinations():
    from .photos import apply_demo_photos

    for i, (name, country, region, cat, price, days, airport, featured, tagline, best, hl, desc) in enumerate(DESTINATIONS):
        TravelDestination.objects.update_or_create(
            name=name,
            defaults=dict(country=country, region=region, category=cat, price_from=Decimal(price), duration_days=days,
                          nearest_airport=airport, featured=featured, tagline=tagline, best_time=best,
                          highlights=hl, description=desc, sort_order=i),
        )
    apply_demo_photos()


def seed_bookings(n=40):
    from .services import send_booking_email

    if TravelBooking.objects.exists():
        return
    rng = random.Random(11)
    names = ["Aarav Sharma", "Emily Johnson", "Priyanka Nair", "Michael Brown", "Sofia Garcia", "Rohan Mehta",
             "Olivia Wilson", "Arjun Reddy", "Chloe Martin", "Daniel Lee", "Ananya Iyer", "James Taylor"]
    dests = list(TravelDestination.objects.all())
    for _ in range(n):
        name = rng.choice(names)
        b = TravelBooking.objects.create(
            full_name=name, email=name.lower().replace(" ", ".") + "@example.com",
            phone=rng.choice(["", f"+1 555 01{rng.randint(10, 99)} {rng.randint(1000, 9999)}"]),
            destination=rng.choice(dests), travel_date=date.today() + timedelta(days=rng.randint(-20, 160)),
            travellers=rng.choice([1, 2, 2, 2, 3, 4]),
            status=rng.choices(["received", "confirmed", "cancel_requested", "cancelled"], [4, 5, 1, 1])[0],
        )
        created = b.created_at - timedelta(days=rng.randint(0, 55), hours=rng.randint(0, 23))
        TravelBooking.objects.filter(pk=b.pk).update(created_at=created)
        h = BookingStatusChange.objects.create(booking=b, to_status="received", actor_label="Customer",
                                               note="Booked on the website", customer_notified=True)
        BookingStatusChange.objects.filter(pk=h.pk).update(created_at=created)
        b.created_at = created
        _seed_followups(b, created, rng)
        send_booking_email(b, "received", deliver=False)
        if b.status in ("confirmed", "cancelled"):
            send_booking_email(b, b.status, deliver=False)


def _seed_followups(b, created, rng):
    if b.status == "received":
        return
    agent = rng.choice(["Priya", "Rahul", "Sarah"])
    note = {"confirmed": "Hotel and transfers confirmed with the supplier.",
            "cancelled": "Customer cancelled by phone; no penalty within the free-cancellation window.",
            "cancel_requested": "Change of plans."}[b.status]
    h = BookingStatusChange.objects.create(booking=b, from_status="received", to_status=b.status,
                                           actor_label="Customer" if b.status == "cancel_requested" else agent,
                                           note=note, customer_notified=b.status != "cancel_requested")
    BookingStatusChange.objects.filter(pk=h.pk).update(created_at=created + timedelta(hours=rng.randint(2, 30)))
    if b.status == "confirmed" and rng.random() < 0.5:
        BookingNote.objects.create(booking=b, text="Customer prefers a sea-view room if available.")
