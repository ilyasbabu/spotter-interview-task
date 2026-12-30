"""Connect route candidates to the fuel optimizer and price the initial fuel."""

from decimal import Decimal, ROUND_HALF_UP
from math import cos, radians

from django.db.models import F

from apps.stations.models import StationLocation

from .fuel_optimizer import MPG, RANGE_MILES, Station, optimize


def miles(value):
    return Decimal(str(value)).quantize(Decimal("0.000001"))


def starting_price(origin):
    """Approximate the initial fuel price using the closest matched station."""
    x = (F("longitude") - origin.longitude) * cos(radians(origin.latitude))
    y = F("latitude") - origin.latitude
    return (
        StationLocation.objects.order_by(x * x + y * y, "station_id")
        .values_list("station__retail_price", flat=True)
        .first()
    )


def plan_trip(route, candidates):
    distance = miles(route.distance_miles)
    stations = [
        Station(
            c.location.station_id,
            miles(c.mile),
            miles(c.offset_miles),
            c.location.station.retail_price,
        )
        for c in candidates
    ]
    plan = optimize(distance, stations)
    detours = sum(2 * p.station.offset for p in plan.purchases)
    gallons = (distance + detours) / MPG
    initial_gallons_used = min(gallons, Decimal(RANGE_MILES) / MPG)
    purchased = sum((p.gallons for p in plan.purchases), Decimal(0))
    spent = sum((p.cost for p in plan.purchases), Decimal("0.00"))
    price = starting_price(route.coordinates[0])
    estimated_cost = None
    if price is not None:
        initial_cost = (initial_gallons_used * price).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        estimated_cost = str(initial_cost + spent)

    summary = {
        "distance_miles": round(float(distance), 3),
        "estimated_detour_miles": round(float(detours), 3),
        "estimated_total_miles": round(float(distance + detours), 3),
        "fuel_consumed_gallons": float(gallons),
        "fuel_purchased_gallons": float(purchased),
        "fuel_remaining_gallons": float(Decimal(RANGE_MILES) / MPG + purchased - gallons),
        "total_fuel_stops": len(plan.purchases),
        "total_money_spent": str(spent),
        "estimated_start_price_per_gallon": str(price) if price is not None else None,
        "estimated_trip_fuel_cost": estimated_cost,
        "currency": "USD",
    }
    return summary, plan.purchases
