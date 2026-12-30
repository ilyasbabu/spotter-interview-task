from rest_framework.decorators import api_view
from rest_framework.response import Response

from .serializers import RouteRequestSerializer
from .services.routing import RoutingError, get_route
from .services.station_finder import CORRIDOR_MILES, find_stations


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


@api_view(["POST"])
def route_preview(request):
    serializer = RouteRequestSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    try:
        route = get_route(**serializer.validated_data)
    except RoutingError as exc:
        return Response({"detail": str(exc)}, status=exc.status)

    stations = find_stations(route)
    return Response({
        "distance_miles": round(route.distance_miles, 3),
        "duration_seconds": route.duration_seconds,
        "corridor_miles": CORRIDOR_MILES,
        "stations": [station_details(station) for station in stations],
        "geometry": {"type": "LineString", "coordinates": route.coordinates},
        "attribution": "© openrouteservice.org by HeiGIT | © OpenStreetMap contributors",
    })
