import csv
import re
from functools import cache
from typing import NamedTuple

from django.conf import settings


class Point(NamedTuple):
    """GeoJSON and the routing API both put longitude first."""

    longitude: float
    latitude: float


class City(NamedTuple):
    name: str
    state: str


STATE_NAMES = {
    "AL": "Alabama",
    "AK": "Alaska",
    "AZ": "Arizona",
    "AR": "Arkansas",
    "CA": "California",
    "CO": "Colorado",
    "CT": "Connecticut",
    "DE": "Delaware",
    "FL": "Florida",
    "GA": "Georgia",
    "HI": "Hawaii",
    "ID": "Idaho",
    "IL": "Illinois",
    "IN": "Indiana",
    "IA": "Iowa",
    "KS": "Kansas",
    "KY": "Kentucky",
    "LA": "Louisiana",
    "ME": "Maine",
    "MD": "Maryland",
    "MA": "Massachusetts",
    "MI": "Michigan",
    "MN": "Minnesota",
    "MS": "Mississippi",
    "MO": "Missouri",
    "MT": "Montana",
    "NE": "Nebraska",
    "NV": "Nevada",
    "NH": "New Hampshire",
    "NJ": "New Jersey",
    "NM": "New Mexico",
    "NY": "New York",
    "NC": "North Carolina",
    "ND": "North Dakota",
    "OH": "Ohio",
    "OK": "Oklahoma",
    "OR": "Oregon",
    "PA": "Pennsylvania",
    "RI": "Rhode Island",
    "SC": "South Carolina",
    "SD": "South Dakota",
    "TN": "Tennessee",
    "TX": "Texas",
    "UT": "Utah",
    "VT": "Vermont",
    "VA": "Virginia",
    "WA": "Washington",
    "WV": "West Virginia",
    "WI": "Wisconsin",
    "WY": "Wyoming",
    "DC": "District of Columbia",
}


def state_code(value):
    if value.upper() in STATE_NAMES:
        return value.upper()
    return next(
        (code for code, name in STATE_NAMES.items() if name.casefold() == value.casefold()),
        None,
    )


def city_name(value):
    return re.sub(r"^saint ", "st ", " ".join(value.casefold().replace(".", "").split()))


@cache
def local_cities():
    """Preserve the directory's original spelling for display."""
    with (settings.BASE_DIR / "data" / "cities.csv").open(encoding="utf-8", newline="") as file:
        return {
            City(row["city"], row["state"]): Point(
                float(row["longitude"]), float(row["latitude"])
            )
            for row in csv.DictReader(file)
        }


@cache
def city_directory():
    return {
        City(city_name(city.name), city.state): point
        for city, point in local_cities().items()
    }
