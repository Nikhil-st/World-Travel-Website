"""Stock photography for the public site (Unsplash licence: free to use, no attribution required).

Destination photos are stored on each TravelDestination as `image_url`, so staff can replace any of them
from the admin (upload or another link) without a code change. `apply_demo_photos()` only fills in
destinations that have no photo yet, so it never overwrites a photo staff chose.
"""
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

UNSPLASH = "https://images.unsplash.com/photo-{}?auto=format&fit=crop&q=75&w={}"


def unsplash(photo_id: str, width: int = 1200) -> str:
    return UNSPLASH.format(photo_id, width)


def resized(url: str, width: int) -> str:
    """Same Unsplash photo at another width (for srcset). Other URLs are returned unchanged."""
    if not url or "images.unsplash.com" not in url:
        return url
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query))
    query["w"] = str(width)
    return urlunsplit(parts._replace(query=urlencode(query)))


# slug -> (Unsplash photo id, alt text)
DESTINATION_PHOTOS = {
    "bali": ("1537996194471-e657df975ab4", "Pura Ulun Danu Bratan temple reflected in Lake Bratan, Bali"),
    "maldives": ("1514282401047-d79a71a590e8", "Overwater villas above a turquoise lagoon in the Maldives"),
    "dubai": ("1512453979798-5ea266f8880c", "Dubai skyline with the Burj Khalifa at sunset"),
    "paris": ("1502602898657-3e91760cbb34", "The Eiffel Tower above the rooftops of Paris"),
    "santorini": ("1570077188670-e3a8d69ac5ff", "White houses of Oia on the Santorini cliffs at dusk"),
    "swiss-alps": ("1530122037265-a5f1f91d3b99", "Alpine village beneath steep cliffs and snow peaks in Switzerland"),
    "london": ("1513635269975-59663e0ac1ad", "Big Ben and Westminster Bridge in London"),
    "rome": ("1552832230-c0197dd311b5", "The Colosseum in Rome"),
    "new-york": ("1496442226666-8d4d0e62e6e9", "Manhattan skyline, New York City"),
    "cancun": ("1510097467424-192d713fd8b2", "Aerial view of the Cancun hotel zone and Caribbean beach"),
    "kerala-backwaters": ("1602216056096-3b40cc0c9944", "Houseboat on the palm-lined Kerala backwaters"),
    "rajasthan-royal-tour": ("1599661046289-e31897846e41", "Amber Fort in golden light, Jaipur, Rajasthan"),
    "goa": ("1512343879784-a960bf40e7f2", "Palm-fringed beach and turquoise sea in Goa"),
    "kashmir": ("1566837497312-7be7830ae9b1", "Tulip garden below the mountains of Srinagar, Kashmir"),
    "ladakh": ("1581793745862-99fde7fa73d2", "Motorcyclist on a mountain road in Ladakh"),
    "bangkok-phuket": ("1552465011-b4e21bf6e79a", "Longtail boats on a beach with limestone cliffs, southern Thailand"),
    "singapore": ("1525625293386-3f8f99389edd", "Marina Bay Sands and the Singapore waterfront at sunset"),
    "cape-town": ("1580060839134-75a5edca2e99", "Table Mountain above Cape Town and the Atlantic coast"),
}

# Site imagery used by the home page sections
HERO = ("1436491865332-7a61a109cc05", "View over an aircraft wing above the clouds at sunrise")
CATEGORY_PHOTOS = {
    "beach": "1507525428034-b723cf961d3e",
    "city": "1496442226666-8d4d0e62e6e9",
    "mountain": "1530122037265-a5f1f91d3b99",
    "heritage": "1599661046289-e31897846e41",
    "adventure": "1581793745862-99fde7fa73d2",
}
SERVICE_PHOTOS = {
    "flights": "1436491865332-7a61a109cc05",
    "holidays": "1488646953014-85cb44e25828",
    "stays": "1549294413-26f195200c16",
    "cruises": "1548574505-5e239809ee19",
    "cars": "1449965408869-eaa3f722e40d",
}


def apply_demo_photos() -> int:
    """Give every destination without a photo its stock photo. Returns how many were updated."""
    from .models import TravelDestination

    updated = 0
    for d in TravelDestination.objects.filter(image="", image_url=""):
        if d.slug in DESTINATION_PHOTOS:
            photo_id, alt = DESTINATION_PHOTOS[d.slug]
            d.image_url = unsplash(photo_id)
            d.image_alt = d.image_alt or alt
            d.save(update_fields=["image_url", "image_alt", "updated_at"])
            updated += 1
    return updated
