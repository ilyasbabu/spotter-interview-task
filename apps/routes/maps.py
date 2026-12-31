"""Render a snapshot of a plan without requesting a second route."""

from uuid import uuid4

from django.core.cache import cache
from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

MAP_TTL = 3600


def location_label(value):
    if isinstance(value, str):
        return ", ".join(part.strip() for part in value.split(","))
    return f"{float(value['latitude']):.4f}, {float(value['longitude']):.4f}"


def map_links(request, plan):
    map_id = uuid4()
    cache.set(f"map:{map_id}", plan, timeout=MAP_TTL)
    return {
        "map_url": request.build_absolute_uri(reverse("route-map", args=[map_id])),
        "route_geojson_url": request.build_absolute_uri(reverse("route-geojson", args=[map_id])),
    }


@require_safe
@never_cache
def route_map(request, map_id):
    plan = cache.get(f"map:{map_id}")
    if plan is None:
        return render(request, "routes/expired.html", status=404)
    hours, minutes = divmod(round(plan["duration_seconds"] / 60), 60)
    return render(request, "routes/map.html", {
        "plan": plan,
        "map_id": map_id,
        "duration": f"{hours} hr {minutes} min" if hours else f"{minutes} min",
    })


def point_feature(coordinates, **properties):
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": coordinates},
        "properties": properties,
    }


@require_safe
@never_cache
def route_geojson(request, map_id):
    plan = cache.get(f"map:{map_id}")
    if plan is None:
        raise Http404
    coordinates = plan["geometry"]["coordinates"]
    features = [
        {
            "type": "Feature",
            "geometry": plan["geometry"],
            "properties": {"kind": "route", **plan["summary"]},
        },
        point_feature(coordinates[0], kind="start", name=plan["start"]),
    ]
    for number, stop in enumerate(plan["fuel_stops"], 1):
        features.append(point_feature(
            [stop["longitude"], stop["latitude"]], kind="fuel_stop", number=number, **stop
        ))
    features.append(point_feature(coordinates[-1], kind="finish", name=plan["finish"]))
    return JsonResponse(
        {"type": "FeatureCollection", "features": features, "attribution": plan["attribution"]},
        content_type="application/geo+json",
        headers={"Content-Disposition": 'attachment; filename="fuel-route.geojson"'},
    )
