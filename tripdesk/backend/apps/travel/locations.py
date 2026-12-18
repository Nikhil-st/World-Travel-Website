"""
Turn whatever a person types for a place ("new york", "Port of Spain",
"Thiruvananthapuram", "JFK") into an airport code the suppliers understand.

Customers and agents should never have to know IATA codes; we store what
they typed and resolve it only when a supplier needs a code.
"""
from __future__ import annotations

import re

# City / common name -> main airport. Lower-case keys; extend freely.
CITY_TO_IATA = {
    # United States & Canada
    "new york": "JFK", "new york city": "JFK", "nyc": "JFK", "newark": "EWR", "los angeles": "LAX",
    "la": "LAX", "chicago": "ORD", "miami": "MIA", "san francisco": "SFO", "dallas": "DFW",
    "houston": "IAH", "atlanta": "ATL", "washington": "IAD", "washington dc": "IAD", "boston": "BOS",
    "seattle": "SEA", "las vegas": "LAS", "orlando": "MCO", "honolulu": "HNL", "denver": "DEN",
    "phoenix": "PHX", "philadelphia": "PHL", "detroit": "DTW", "toronto": "YYZ", "vancouver": "YVR",
    # Caribbean & Latin America
    "cancun": "CUN", "mexico city": "MEX", "georgetown": "GEO", "port of spain": "POS",
    "kingston": "KIN", "montego bay": "MBJ", "punta cana": "PUJ", "santo domingo": "SDQ",
    "san juan": "SJU", "bogota": "BOG", "lima": "LIM", "sao paulo": "GRU", "buenos aires": "EZE",
    # Europe
    "london": "LHR", "paris": "CDG", "rome": "FCO", "milan": "MXP", "madrid": "MAD", "barcelona": "BCN",
    "amsterdam": "AMS", "frankfurt": "FRA", "munich": "MUC", "zurich": "ZRH", "geneva": "GVA",
    "interlaken": "ZRH", "athens": "ATH", "santorini": "JTR", "istanbul": "IST", "lisbon": "LIS",
    "dublin": "DUB", "vienna": "VIE", "prague": "PRG",
    # Middle East & Africa
    "dubai": "DXB", "abu dhabi": "AUH", "doha": "DOH", "cairo": "CAI", "cape town": "CPT",
    "johannesburg": "JNB", "nairobi": "NBO", "marrakech": "RAK",
    # India & South Asia
    "delhi": "DEL", "new delhi": "DEL", "noida": "DEL", "mumbai": "BOM", "bombay": "BOM",
    "bangalore": "BLR", "bengaluru": "BLR", "chennai": "MAA", "hyderabad": "HYD", "kolkata": "CCU",
    "goa": "GOI", "jaipur": "JAI", "kochi": "COK", "cochin": "COK", "kerala": "COK", "munnar": "COK",
    "thiruvananthapuram": "TRV", "trivandrum": "TRV", "amritsar": "ATQ", "ahmedabad": "AMD",
    "srinagar": "SXR", "kashmir": "SXR", "leh": "IXL", "ladakh": "IXL", "udaipur": "UDR",
    "varanasi": "VNS", "kathmandu": "KTM", "colombo": "CMB", "male": "MLE", "maldives": "MLE",
    # East & South-East Asia, Oceania
    "bali": "DPS", "denpasar": "DPS", "singapore": "SIN", "bangkok": "BKK", "phuket": "HKT",
    "kuala lumpur": "KUL", "tokyo": "HND", "osaka": "KIX", "seoul": "ICN", "hong kong": "HKG",
    "shanghai": "PVG", "beijing": "PEK", "sydney": "SYD", "melbourne": "MEL", "auckland": "AKL",
}
KNOWN_CODES = set(CITY_TO_IATA.values())


class UnknownLocation(ValueError):
    pass


def _clean(text: str) -> str:
    # "New York (JFK)" / "New York, USA" / "  new   york " -> "new york"
    text = re.sub(r"\(.*?\)", " ", text or "")
    text = text.split(",")[0]
    return re.sub(r"\s+", " ", text).strip().lower()


def resolve_airport(text: str) -> str:
    """Return a 3-letter airport code for a city name or code, or raise UnknownLocation."""
    raw = (text or "").strip()
    if not raw:
        raise UnknownLocation("Please enter a city or airport.")
    paren = re.search(r"\(([A-Za-z]{3})\)", raw)  # "London (LHR)"
    if paren:
        return paren.group(1).upper()
    name = _clean(raw)
    if name in CITY_TO_IATA:
        return CITY_TO_IATA[name]
    if re.fullmatch(r"[a-z]{3}", name):
        return name.upper()  # looks like a code already (JFK, lhr)

    from apps.catalog.models import Airport  # admin-managed airports extend the built-in list

    match = Airport.objects.filter(city__iexact=name).first() or Airport.objects.filter(city__icontains=name).first()
    if match:
        return match.iata
    starts = [city for city in CITY_TO_IATA if city.startswith(name)] if len(name) >= 3 else []
    if len(starts) == 1:
        return CITY_TO_IATA[starts[0]]
    raise UnknownLocation(f"We couldn't find an airport for “{raw[:60]}”. Try the nearest major city.")


def location_suggestions() -> list[str]:
    """Display names for autocomplete lists: 'New York (JFK)'."""
    seen, out = set(), []
    for city, code in CITY_TO_IATA.items():
        if len(city) <= 3 or (city, code) in seen:
            continue
        seen.add((city, code))
        out.append(f"{city.title()} ({code})")
    return sorted(out)
