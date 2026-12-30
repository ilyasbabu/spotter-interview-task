from dataclasses import dataclass
from math import isfinite
from urllib.parse import quote

import requests
from django.conf import settings
from django.core.cache import cache

from ..locations import STATE_NAMES, City, Point, city_directory, city_name, state_code

API_ROOT = "https://api.heigit.org"
USA_COUNTRY_ID = 214  # openrouteservice country list, not the ISO numeric code
METERS_PER_MILE = 1609.344


class RoutingError(Exception):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Route:
    coordinates: list[Point]
    distance_miles: float
    duration_seconds: float


def _request(method, path, **kwargs):
    if not settings.ORS_API_KEY:
        raise RoutingError("Routing is not configured. Set ORS_API_KEY.", 503)
    try:
        response = requests.request(
            method,
            API_ROOT + path,
            headers={"Authorization": settings.ORS_API_KEY},
            timeout=(3, 12),
            allow_redirects=False,
            **kwargs,
        )
        if response.status_code in (401, 403, 429):
            raise RoutingError("Routing service unavailable. Check API key or quota.", 503)
        if response.status_code in (400, 404, 422):
            raise RoutingError("Unable to route between these locations.", 422)
        if response.status_code != 200:
            raise RoutingError("Routing provider request failed.")
        return response.json()
    except requests.Timeout as exc:
        raise RoutingError("Routing provider timed out.", 504) from exc
    except (requests.RequestException, ValueError) as exc:
        raise RoutingError("Could not read the routing provider response.") from exc


def _point(pair):
    lon, lat = pair
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise ValueError("Invalid coordinates")
    return Point(lon, lat)


def resolve(location: Point | City) -> Point:
    if isinstance(location, Point):
        return location
    if point := city_directory().get(location):
        return point

    key = f"photon:v1:{location.state}:{quote(location.name)}"
    if point := cache.get(key):
        return point
    data = _request(
        "GET",
        "/photon/v1/api",
        params={
            "q": f"{location.name}, {STATE_NAMES[location.state]}",
            "countrycode": "US",
            "layer": "city",
            "limit": 5,
            "lang": "en",
        },
    )
    try:
        for feature in data["features"]:
            props = feature["properties"]
            if (
                props.get("countrycode", "").upper() == "US"
                and state_code(props.get("state", "")) == location.state
                and city_name(props.get("name", "")) == location.name
            ):
                point = _point(feature["geometry"]["coordinates"])
                cache.set(key, point, timeout=86400)
                return point
    except (KeyError, ValueError, TypeError, AttributeError) as exc:
        raise RoutingError("Invalid geocoding response.") from exc
    raise RoutingError(f"City not found in {location.state}. Check the city and state.", 422)


def parse_route(data) -> Route:
    try:
        features = data["features"]
        if not features:
            raise RoutingError("No driving route found.", 422)
        geometry = features[0]["geometry"]
        properties = features[0]["properties"]
        if geometry["type"] != "LineString":
            raise ValueError
        points = [_point(pair) for pair in geometry["coordinates"]]
        summary = properties["summary"]
        distance = float(summary["distance"])
        duration = float(summary["duration"])
        if not points or all(point == points[0] for point in points):
            raise ValueError
        if not isfinite(distance) or distance <= 0 or not isfinite(duration) or duration < 0:
            raise ValueError
        sections = properties["extras"]["countryinfo"]["values"]
        if sections[0][0] != 0 or sections[-1][1] != len(points) - 1:
            raise ValueError
        if sections[0][2] != USA_COUNTRY_ID or sections[-1][2] != USA_COUNTRY_ID:
            raise RoutingError("Start and finish must both be in the United States.", 422)
        return Route(points, distance / METERS_PER_MILE, duration)
    except (KeyError, ValueError, TypeError, IndexError, OverflowError) as exc:
        raise RoutingError("Invalid directions response.") from exc


def get_route(start, finish) -> Route:
    origin = resolve(start)
    destination = resolve(finish)
    if origin == destination:
        raise RoutingError("Start and finish must be different.", 400)
    key = "ors:car:v1:" + ",".join(map(str, (*origin, *destination)))
    if route := cache.get(key):
        return route
    data = _request(
        "POST",
        "/openrouteservice/v2/directions/driving-car/geojson",
        json={
            "coordinates": [list(origin), list(destination)],
            "instructions": False,
            "units": "m",
            "extra_info": ["countryinfo"],
        },
    )
    route = parse_route(data)
    cache.set(key, route, timeout=3600)
    return route
