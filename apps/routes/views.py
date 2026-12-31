from django.shortcuts import render
from django.views.decorators.http import require_safe
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .locations import local_cities
from .maps import location_label, map_links
from .serializers import RouteRequestSerializer
from .services.fuel_optimizer import MPG, RANGE_MILES, InsufficientCoverage
from .services.planning import plan_trip
from .services.routing import RoutingError, get_route
from .services.station_finder import CORRIDOR_MILES, find_stations

ATTRIBUTION = "© openrouteservice.org by HeiGIT | © OpenStreetMap contributors"


@require_safe
def planner(request):
    return render(request, "routes/planner.html", {
        "cities": [f"{city.name}, {city.state}" for city in local_cities()],
        "range_miles": RANGE_MILES,
        "mpg": MPG,
        "tank_gallons": RANGE_MILES / MPG,
    })


def station_details(candidate):
    location = candidate.location
    station = location.station
    return {
        "opis_id": station.pk,
        "name": station.name,
        "address": station.address,
        "city": station.city,
        "state": station.state,
        "latitude": location.latitude,
        "longitude": location.longitude,
        "match_method": location.method,
        "price_per_gallon_usd": str(station.retail_price),
        "mile": round(candidate.mile, 3),
        "offset_miles": round(candidate.offset_miles, 3),
    }


def route_for_request(request):
    serializer = RouteRequestSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    return get_route(**serializer.validated_data)


@api_view(["POST"])
def route_preview(request):
    try:
        route = route_for_request(request)
    except RoutingError as exc:
        return Response({"detail": str(exc)}, status=exc.status)

    stations = find_stations(route)
    return Response({
        "distance_miles": round(route.distance_miles, 3),
        "duration_seconds": route.duration_seconds,
        "corridor_miles": CORRIDOR_MILES,
        "stations": [station_details(station) for station in stations],
        "geometry": {"type": "LineString", "coordinates": route.coordinates},
        "attribution": ATTRIBUTION,
    })


@api_view(["POST"])
def route_plan(request):
    try:
        route = route_for_request(request)
    except RoutingError as exc:
        return Response({"detail": str(exc)}, status=exc.status)

    # A full starting tank covers short trips, so no pump search is needed.
    candidates = find_stations(route) if route.distance_miles > RANGE_MILES else []
    try:
        summary, purchases = plan_trip(route, candidates)
    except InsufficientCoverage:
        return Response({
            "code": "insufficient_station_coverage",
            "detail": "The available stations cannot cover this route within the 500-mile range.",
            "distance_miles": round(route.distance_miles, 3),
            "candidate_count": len(candidates),
        }, status=422)

    by_id = {c.location.station_id: c for c in candidates}
    stops = []
    departure_range = RANGE_MILES
    for purchase in purchases:
        arrival = purchase.arrival_miles / MPG
        leg_miles = departure_range - purchase.arrival_miles
        departure_range = purchase.arrival_miles + purchase.gallons * MPG
        stops.append({
            **station_details(by_id[purchase.station.opis_id]),
            "estimated_leg_miles": round(float(leg_miles), 3),
            "arrival_gallons": float(arrival),
            "fuel_to_purchase_gallons": float(purchase.gallons),
            "departure_gallons": float(arrival + purchase.gallons),
            "cost": str(purchase.cost),
        })
    summary["estimated_final_leg_miles"] = (
        round(float(departure_range), 3) if stops else summary["distance_miles"]
    )
    plan = {
        "start": location_label(request.data["start"]),
        "finish": location_label(request.data["finish"]),
        "duration_seconds": route.duration_seconds,
        "summary": summary,
        "vehicle": {
            "range_miles": RANGE_MILES,
            "mpg": MPG,
            "starting_gallons": RANGE_MILES / MPG,
        },
        "fuel_stops": stops,
        "geometry": {"type": "LineString", "coordinates": route.coordinates},
        "attribution": ATTRIBUTION,
    }
    return Response({**map_links(request, plan), **plan})
