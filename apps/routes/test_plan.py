"""Exercise the complete plan endpoint, replacing only the provider transport."""

from decimal import Decimal
from unittest.mock import patch

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from apps.stations.models import FuelStation

from .tests import add_station, directions, response


@override_settings(ORS_API_KEY="test-key")
class PlanIntegrationTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        provider = patch("apps.routes.services.routing.requests.request")
        self.request = provider.start()
        self.addCleanup(provider.stop)
        self.url = reverse("route-plan")
        self.body = {
            "start": {"longitude": -120, "latitude": 41},
            "finish": {"longitude": -90, "latitude": 41},
        }

    def post(self, body=None):
        return self.client.post(self.url, self.body if body is None else body, format="json")

    def supply_route(self, miles):
        self.request.return_value = directions([[-120, 41], [-90, 41]], miles=miles)

    def test_exactly_one_tank_skips_corridor_search(self):
        self.supply_route(500)
        add_station(1, -120, 41)
        # Only the initial fuel valuation needs a database query.
        with self.assertNumQueries(1):
            result = self.post()
        self.assertEqual(result.status_code, 200)
        plan = result.json()
        self.assertEqual(plan["fuel_stops"], [])
        self.assertEqual(plan["summary"]["total_money_spent"], "0.00")
        self.assertEqual(plan["summary"]["fuel_remaining_gallons"], 0)
        self.request.assert_called_once()

    def test_long_route_one_call_fresh_prices_and_feasible_legs(self):
        self.supply_route(1500)
        # On this test line one degree of longitude corresponds to 50 miles.
        for mile, price in [(400, 2), (480, 5), (800, 3), (1100, 4), (1300, 2.5)]:
            add_station(mile, -120 + mile / 50, 41)
            FuelStation.objects.filter(pk=mile).update(retail_price=price)

        with self.assertNumQueries(2):
            result = self.post()
        self.assertEqual(result.status_code, 200)
        plan = result.json()
        stops = plan["fuel_stops"]
        self.assertEqual([s["opis_id"] for s in stops], [400, 800, 1300])
        self.assertEqual([s["fuel_to_purchase_gallons"] for s in stops], [40, 40, 20])
        summary = plan["summary"]
        self.assertEqual(summary["total_money_spent"], "250.00")
        self.assertEqual(sum(Decimal(s["cost"]) for s in stops), Decimal("250"))
        self.assertEqual(summary["estimated_trip_fuel_cost"], "350.00")
        remaining = 50
        for stop in stops:
            remaining -= stop["estimated_leg_miles"] / 10
            self.assertGreaterEqual(remaining, 0)
            self.assertEqual(remaining, stop["arrival_gallons"])
            remaining += stop["fuel_to_purchase_gallons"]
            self.assertEqual(remaining, stop["departure_gallons"])
            self.assertLessEqual(remaining, 50)
        self.assertEqual(remaining * 10, summary["estimated_final_leg_miles"])

        FuelStation.objects.filter(pk=400).update(retail_price="7.00")
        updated = self.post().json()
        self.assertEqual(updated["fuel_stops"][0]["opis_id"], 480)
        self.assertNotEqual(updated["summary"]["total_money_spent"], "250.00")
        for url in (plan["map_url"], plan["route_geojson_url"]):
            self.assertEqual(self.client.get(url).status_code, 200)
        self.request.assert_called_once()

    def test_one_or_two_geocodes_plus_directions_then_no_more_calls(self):
        def geocode(city, point):
            return response({"features": [{
                "geometry": {"coordinates": point},
                "properties": {"name": city, "state": "Illinois", "countrycode": "US"},
            }]})

        for finish, destination, expected in [
            ("Chicago, IL", [-87.6298, 41.87811], ["GET", "POST"]),
            ("Peoria, IL", [-89.59, 40.69], ["GET", "GET", "POST"]),
        ]:
            with self.subTest(finish=finish):
                cache.clear()
                self.request.reset_mock()
                replies = [geocode("Springfield", [-89.65, 39.8])]
                if finish == "Peoria, IL":
                    replies.append(geocode("Peoria", destination))
                replies.append(directions([[-89.65, 39.8], destination]))
                self.request.side_effect = replies
                body = {"start": "Springfield, IL", "finish": finish}
                for _ in range(2):
                    self.assertEqual(self.post(body).status_code, 200)
                self.assertEqual([call.args[0] for call in self.request.call_args_list], expected)

    def test_failed_coverage_can_recover_using_cached_directions(self):
        self.supply_route(900)
        result = self.post()
        self.assertEqual(result.status_code, 422)
        self.assertEqual(result.json()["code"], "insufficient_station_coverage")
        self.assertNotIn("map_url", result.json())
        add_station(1, -105, 41)
        self.assertEqual(self.post().status_code, 200)
        self.request.assert_called_once()

    def test_invalid_and_unroutable_inputs_never_create_a_plan(self):
        for start in ("Toronto, ON", "Chicago, Illinois", {"latitude": 999, "longitude": 0}):
            result = self.post({"start": start, "finish": "Chicago, IL"})
            self.assertEqual(result.status_code, 400)
        self.request.assert_not_called()
        self.request.side_effect = [
            directions([[-120, 41], [-90, 41]], country=34),
            response({"features": []}),
        ]
        for _ in range(2):
            result = self.post()
            self.assertEqual(result.status_code, 422)
            self.assertNotIn("map_url", result.json())
