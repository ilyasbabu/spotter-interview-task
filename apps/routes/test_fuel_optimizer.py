from decimal import Decimal
from random import Random
from unittest.mock import patch

from django.test import SimpleTestCase
from django.urls import reverse
from rest_framework.test import APITestCase

from .locations import Point
from .services.fuel_optimizer import InsufficientCoverage, Station, optimize
from .services.routing import Route
from .tests import add_station


def stop(mile, price, offset=0):
    return Station(mile, Decimal(mile), Decimal(offset), Decimal(price))


def exhaustive_cost(distance, stations):
    """Independent reference for trips on a 50-mile grid. Try every purchase."""
    # Keys are miles of range remaining on the main road after the return detour.
    costs = {500: Decimal(0)}
    previous = 0
    for station in stations:
        updated = {}
        for fuel, cost in costs.items():
            remaining = fuel - (station.mile - previous)
            if remaining < 0:
                continue
            # Pass without stopping, or drive to the pump and buy 5, 10, ... gallons.
            updated[remaining] = min(cost, updated.get(remaining, cost))
            arrival = remaining - station.offset
            if arrival < 0:
                continue
            for bought in range(50, int(500 - arrival) + 1, 50):
                departure = arrival + bought - station.offset
                amount = cost + station.price * bought / 10
                updated[departure] = min(amount, updated.get(departure, amount))
        previous = station.mile
        costs = updated
    return min(
        (cost for fuel, cost in costs.items() if fuel >= distance - previous),
        default=None,
    )


class FuelOptimizerTests(SimpleTestCase):
    def test_full_starting_tank(self):
        for distance in [100, 500]:
            self.assertFalse(optimize(Decimal(distance), [stop(25, 1)]).purchases)

    def test_exact_range_and_partial_purchase(self):
        plan = optimize(Decimal(501), [stop(500, "3.55")])
        self.assertEqual(len(plan.purchases), 1)
        purchase = plan.purchases[0]
        self.assertEqual(purchase.arrival_miles, 0)
        self.assertEqual(purchase.gallons, Decimal("0.1"))
        self.assertEqual(purchase.cost, Decimal("0.36"))

    def test_skip_expensive_station_and_buy_only_to_reach_cheaper_one(self):
        plan = optimize(Decimal(900), [stop(300, 3), stop(480, 5), stop(600, 2)])
        self.assertEqual(
            [(p.station.mile, p.gallons) for p in plan.purchases],
            [(300, 10), (600, 30)],
        )
        self.assertEqual(plan.cost, 90)

    def test_fill_when_next_stop_is_more_expensive(self):
        plan = optimize(Decimal(1200), [stop(400, 2), stop(900, 4)])
        self.assertEqual([p.gallons for p in plan.purchases], [40, 30])
        self.assertEqual(plan.cost, 200)

    def test_access_mileage_can_change_the_best_price(self):
        plan = optimize(Decimal(650), [stop(240, "2.99", 2), stop(300, 3)])
        self.assertEqual([p.station.mile for p in plan.purchases], [300])
        self.assertEqual(plan.cost, 45)

    def test_unreachable_stops_and_coverage_gaps(self):
        for stations in [[], [stop(500, 3, 1)], [stop(100, 4), stop(601, 1)]]:
            with self.assertRaises(InsufficientCoverage):
                optimize(Decimal(800), stations)

    def test_equal_price_prefers_fewer_stops(self):
        plan = optimize(Decimal(800), [stop(100, 2), stop(350, 2), stop(600, 2)])
        self.assertEqual(len(plan.purchases), 1)
        self.assertEqual(plan.cost, 60)

    def test_matches_exhaustive_reference(self):
        rng = Random(500)
        for _ in range(300):
            distance = rng.randrange(550, 2600, 50)
            positions = rng.sample(range(50, distance, 50), rng.randint(1, 10))
            stations = [
                stop(mile, rng.randint(2, 6), rng.choice([0, 0, 50]))
                for mile in sorted(positions)
            ]
            expected = exhaustive_cost(distance, stations)
            with self.subTest(distance=distance, stations=stations):
                if expected is None:
                    with self.assertRaises(InsufficientCoverage):
                        optimize(Decimal(distance), stations)
                else:
                    plan = optimize(Decimal(distance), stations)
                    self.assertEqual(plan.cost, expected)
                    fuel = Decimal(500)
                    previous = 0
                    for purchase in plan.purchases:
                        station = purchase.station
                        fuel -= station.mile - previous + station.offset
                        self.assertEqual(purchase.arrival_miles, fuel)
                        self.assertGreaterEqual(fuel, 0)
                        self.assertGreater(purchase.gallons, 0)
                        fuel += purchase.gallons * 10
                        self.assertLessEqual(fuel, 500)
                        fuel -= station.offset
                        previous = station.mile
                    self.assertEqual(fuel, distance - previous)


class PlanEndpointTests(APITestCase):
    def post_plan(self, distance):
        route = Route([Point(-100.0, 35.0), Point(-99.0, 35.0)], distance, 7200)
        with patch("apps.routes.views.get_route", return_value=route):
            return self.client.post(
                reverse("route-plan"),
                {"start": "Chicago, IL", "finish": "Dallas, TX"},
                format="json",
            )

    def test_short_trip_has_consumption_but_no_fuel_purchases(self):
        add_station(1, -99.5, 35)
        result = self.post_plan(100).json()
        self.assertEqual(result["fuel_stops"], [])
        summary = result["summary"]
        self.assertEqual(summary["fuel_remaining_gallons"], 40)
        self.assertEqual(summary["estimated_final_leg_miles"], 100)
        self.assertEqual(summary["total_money_spent"], "0.00")
        self.assertEqual(summary["estimated_trip_fuel_cost"], "30.07")

    def test_access_distance_counts_both_ways(self):
        add_station(1, -99.5, 35.01)
        result = self.post_plan(800).json()
        summary = result["summary"]
        self.assertAlmostEqual(summary["estimated_detour_miles"], 1.382, places=3)
        self.assertEqual(summary["total_fuel_stops"], 1)
        self.assertEqual(summary["fuel_remaining_gallons"], 0)
        purchase = result["fuel_stops"][0]
        self.assertEqual(purchase["estimated_leg_miles"], 400.691)
        self.assertEqual(summary["estimated_final_leg_miles"], 400.691)
        self.assertAlmostEqual(purchase["fuel_to_purchase_gallons"], 30.1382, places=4)
        self.assertEqual(summary["total_money_spent"], purchase["cost"])

    def test_incomplete_long_route_returns_an_actionable_error(self):
        response = self.post_plan(900)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["code"], "insufficient_station_coverage")
