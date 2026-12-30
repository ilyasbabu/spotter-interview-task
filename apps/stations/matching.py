"""Match fuel prices to station points without using city centers as locations."""

import re
from collections import defaultdict
from dataclasses import dataclass

from .models import StationLocation


# Known variations in the price file and the place directories. Avoid fuzzy
# matching, which can confuse nearby stations with similar names.
BRAND_ALIASES = {
    "allsupsconvenience": "allsups",
    "allsupsconveniencestore": "allsups",
    "allsupsconveniencestores": "allsups",
    "caseysgeneralstore": "caseys",
    "circlekgasstation": "circlek",
    "circlektruckstop": "circlek",
    "flyingjfuelstop": "flyingj",
    "holidaystationstore": "holidaystation",
    "lovescountrystore": "loves",
    "lovestravelcenter": "loves",
    "lovestravelstop": "loves",
    "lovestravelstops": "loves",
    "lovestravelstopsandcountrystores": "loves",
    "lovestruckstop": "loves",
    "maverikadventuresfirststop": "maverik",
    "maverikcountrystore": "maverik",
    "petrostoppingcenter": "petrotravelcenter",
    "pilottruckstop": "pilot",
    "quarlesfleetfueling": "quarles",
    "taexpresstravelcenter": "taexpress",
}

# Only accept bare trailing numbers on chains using that directory format.
STORE_SUFFIX = re.compile(
    r"^(circle k|7-eleven|maverik|allsup['’]?s(?: convenience store)?)\s+(\d{3,})$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Place:
    name: str
    city: str
    state: str
    latitude: float
    longitude: float
    source: str


def normalize(value):
    return re.sub(r"[^a-z0-9]", "", value.casefold())


def normalize_city(city):
    city = re.sub(r"^saint\s+", "st ", city.strip(), flags=re.IGNORECASE)
    city = re.sub(r"^mount\s+", "mt ", city, flags=re.IGNORECASE)
    return normalize(city)


def identity(name):
    """Return the normalized brand or name and any explicit store number."""
    if match := STORE_SUFFIX.fullmatch(name):
        name = f"{match[1]} #{match[2]}"
    label, _, suffix = name.partition("#")
    if label.upper().startswith("TA "):
        # Retain the branch name, e.g. TA Knoxville East vs TA Knoxville West.
        label = re.sub(r"\s+travel\s*(center|plaza)\s*$", "", label, flags=re.I)
    number = re.match(r"\s*0*(\d+)\b", suffix)
    brand = normalize(label)
    brand = re.sub(
        r"^(pilot|flyingj|one9)(travelcenters?|travelplaza|dealer|licensedlocation|franchise)$",
        r"\1",
        brand,
    )
    return BRAND_ALIASES.get(brand, brand), number[1] if number else None


def location_keys(record):
    """Return a local name key and, when available, a numbered store key."""
    brand, number = identity(record.name)
    city = normalize_city(record.city)
    if not brand or not city:
        return ()
    name_key = (record.state, city, brand)
    if not number:
        return (name_key,)
    # These three banners share a store directory and can change over time.
    if brand in {"pilot", "flyingj", "one9"}:
        brand = "pilotnetwork"
    return name_key, (record.state, city, brand, number)


def group_by_location(records, *, relevant=None):
    """Stream the directory once, retaining only keys present in the price file."""
    groups = defaultdict(list)
    for record in records:
        for key in location_keys(record):
            if relevant is None or key in relevant:
                groups[key].append(record)
    return groups


def match_locations(stations, places):
    """Prefer store numbers. Only use a name if it is unique on both sides."""
    matches = {}
    stations = list(stations)
    groups = group_by_location(stations)
    candidates = group_by_location(places, relevant=groups)
    for station in stations:
        keys = location_keys(station)
        if not keys:
            continue
        numbered = len(keys) == 2 and keys[1] in candidates
        key = keys[1] if numbered else keys[0]
        if len(groups[key]) != 1 or len(candidates.get(key, ())) != 1:
            continue
        place = candidates[key][0]
        if not numbered and len(keys) == 2 and identity(place.name)[1]:
            # Both records have store numbers, but they disagree.
            continue
        matches[station.pk] = StationLocation(
            station=station,
            latitude=place.latitude,
            longitude=place.longitude,
            source=place.source,
            method=(
                StationLocation.Method.STORE if numbered else StationLocation.Method.NAME
            ),
        )
    return matches


def resolve_collisions(matches):
    """Keep a sole store-number match at a shared point. Skip unresolved ties."""
    points = defaultdict(list)
    for match in matches.values():
        points[match.latitude, match.longitude].append(match)
    resolved = {}
    for group in points.values():
        if len(group) > 1:
            group = [m for m in group if m.method == StationLocation.Method.STORE]
        if len(group) == 1:
            resolved[group[0].station_id] = group[0]
    return resolved
