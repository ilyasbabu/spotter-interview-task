"""Project stations onto nearby road segments, then sort by route mileage."""

from collections import defaultdict
from dataclasses import dataclass
from itertools import pairwise
from math import cos, floor, hypot, pi, radians

from apps.stations.models import StationLocation

from .routing import Route

MILES_PER_DEGREE = 3958.76 * pi / 180
CELL_DEGREES = 0.1
CORRIDOR_MILES = 2.0


@dataclass(frozen=True)
class Candidate:
    location: StationLocation
    mile: float
    offset_miles: float


def cell(degrees):
    return floor(degrees / CELL_DEGREES)


def station_grid(points):
    """Read the route envelope in one query so new prices are visible on cache hits."""
    latitudes = [p.latitude for p in points]
    longitudes = [p.longitude for p in points]
    padding = CORRIDOR_MILES / MILES_PER_DEGREE
    west_east = padding / cos(radians(max(map(abs, latitudes))))
    stations = StationLocation.objects.select_related("station").filter(
        latitude__range=(min(latitudes) - padding, max(latitudes) + padding),
        longitude__range=(min(longitudes) - west_east, max(longitudes) + west_east),
    )
    grid = defaultdict(list)
    for location in stations:
        grid[cell(location.latitude), cell(location.longitude)].append(location)
    return grid


def nearby_locations(grid, start, end, x_scale):
    lat_pad = CORRIDOR_MILES / MILES_PER_DEGREE
    lon_pad = CORRIDOR_MILES / x_scale
    south, north = sorted((start.latitude, end.latitude))
    west, east = sorted((start.longitude, end.longitude))
    for row in range(cell(south - lat_pad), cell(north + lat_pad) + 1):
        for col in range(cell(west - lon_pad), cell(east + lon_pad) + 1):
            yield from grid.get((row, col), ())


def find_stations(route: Route) -> list[Candidate]:
    grid = station_grid(route.coordinates)
    if not grid:
        return []

    nearest = {}
    distance = 0.0
    for start, end in pairwise(route.coordinates):
        # A local plane is accurate for short road segments. Longitude degrees
        # get shorter with latitude, so use the midpoint of each segment.
        x_scale = MILES_PER_DEGREE * cos(radians((start.latitude + end.latitude) / 2))
        dx = (end.longitude - start.longitude) * x_scale
        dy = (end.latitude - start.latitude) * MILES_PER_DEGREE
        length = hypot(dx, dy)
        if length == 0:
            continue

        for location in nearby_locations(grid, start, end, x_scale):
            x = (location.longitude - start.longitude) * x_scale
            y = (location.latitude - start.latitude) * MILES_PER_DEGREE
            # Project onto the finite segment, including the two endpoints.
            fraction = max(0, min(1, (x * dx + y * dy) / (length * length)))
            offset = hypot(x - fraction * dx, y - fraction * dy)
            if offset > CORRIDOR_MILES:
                continue
            previous = nearest.get(location.pk)
            if previous is None or offset < previous.offset_miles:
                nearest[location.pk] = Candidate(
                    location, distance + fraction * length, offset
                )
        distance += length

    if not distance:
        return []
    # Anchor cumulative geometry distance to the provider's driving distance.
    scale = route.distance_miles / distance
    ordered = sorted(nearest.values(), key=lambda item: (item.mile, item.location.pk))
    return [Candidate(c.location, c.mile * scale, c.offset_miles) for c in ordered]
