from unittest.mock import Mock, patch

import requests
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from apps.stations.models import FuelStation, StationLocation

from .locations import Point, city_directory
from .services.routing import METERS_PER_MILE, Route
from .services.station_finder import find_stations


def add_station(pk, longitude, latitude):
    station = FuelStation.objects.create(
        opis_id=pk, name=f"Stop {pk}", address="I-40", city="Example", state="OK",
        rack_id=99, retail_price="3.00733333",
    )
    StationLocation.objects.create(
        station=station, latitude=latitude, longitude=longitude,
        source="fixture", method=StationLocation.Method.STORE,
    )


def response(data, status=200):
    reply = Mock(status_code=status)
    reply.json.return_value = data
    return reply


def directions(points, country=214, miles=100):
    return response({"features": [{
        "geometry": {"type": "LineString", "coordinates": points},
        "properties": {
            "summary": {"distance": miles * METERS_PER_MILE, "duration": 7200},
            "extras": {"countryinfo": {"values": [[0, len(points) - 1, country]]}},
        },
    }]})


class StationSearchTests(TestCase):
    def test_segment_projection_orders_by_mileage_and_deduplicates(self):
        add_station(1, -99, 35.5)
        add_station(2, -99.5, 35.01)
        add_station(3, -99.01, 35.01)  # near both segments
        add_station(4, -99.5, 35.1)  # in bounding box but too far from route
        points = [Point(-100, 35), Point(-99, 35), Point(-99, 35), Point(-99, 36)]
        with self.assertNumQueries(1):
            hits = find_stations(Route(points, 150, 8000))
            self.assertEqual([item.location.station.pk for item in hits], [2, 3, 1])
        self.assertAlmostEqual(hits[0].offset_miles, 0.691, places=2)
        self.assertAlmostEqual(hits[0].mile, 33.77, delta=0.1)
        self.assertAlmostEqual(hits[-1].mile, 108.77, delta=0.1)
        self.assertEqual(hits[-1].offset_miles, 0)

    def test_buffer_reaches_next_grid_cell_and_clips_to_segment_ends(self):
        add_station(1, -100.01, 34.99)
        add_station(2, -100.05, 35)
        add_station(3, -98.99, 35)
        hits = find_stations(Route([Point(-100, 35), Point(-99, 35)], 60, 4000))
        self.assertEqual([item.location.pk for item in hits], [1, 3])
        self.assertAlmostEqual(hits[0].mile, 0)
        self.assertAlmostEqual(hits[1].mile, 60)
        self.assertGreater(hits[0].offset_miles, 0)


@override_settings(ORS_API_KEY="test-key")
class PreviewTests(APITestCase):
    def setUp(self):
        self.url = reverse("route-preview")
        self.data = {"start": "Chicago, IL", "finish": "Dallas, TX"}
        cache.clear()
        self.addCleanup(cache.clear)
        request = patch("apps.routes.services.routing.requests.request")
        self.request = request.start()
        self.addCleanup(request.stop)

    def post(self, data=None):
        return self.client.post(self.url, self.data if data is None else data, format="json")

    def test_local_cities_take_one_call_and_cache_keeps_prices_fresh(self):
        self.assertEqual(len(city_directory()), 60)
        points = [[-87.6298, 41.87811], [-96.79699, 32.77666]]
        self.request.return_value = directions(points)
        add_station(1, *points[0])
        result = self.post()
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["distance_miles"], 100)
        self.assertEqual(result.json()["geometry"]["coordinates"], points)
        self.assertEqual(result.json()["stations"][0]["price_per_gallon_usd"], "3.00733333")
        self.assertEqual(self.request.call_args.kwargs["json"]["coordinates"], points)
        self.assertEqual(self.request.call_args.kwargs["headers"]["Authorization"], "test-key")
        FuelStation.objects.update(retail_price="3.559")
        cached = self.post({"start": " chicago, Illinois ", "finish": "DALLAS, tx"})
        self.assertEqual(cached.json()["stations"][0]["price_per_gallon_usd"], "3.55900000")
        self.request.assert_called_once()

    def test_coordinates_are_longitude_first_and_empty_corridor_is_valid(self):
        points = [[-100, 35], [-99, 35]]
        self.request.return_value = directions(points)
        result = self.post({
            "start": {"latitude": 35, "longitude": -100},
            "finish": {"latitude": 35, "longitude": -99},
        })
        self.assertEqual(result.json()["stations"], [])
        self.assertEqual(self.request.call_args.kwargs["json"]["coordinates"], points)
        self.request.assert_called_once()

    def test_two_uncached_cities_use_three_calls_and_check_state(self):
        def feature(name, state, point):
            return {
                "geometry": {"coordinates": point},
                "properties": {"name": name, "state": state, "countrycode": "US"},
            }

        points = [[-89.65, 39.8], [-89.59, 40.69]]
        self.request.side_effect = [
            response({"features": [
                feature("Springfield", "Missouri", [-93.3, 37.2]),
                feature("Springfield", "Illinois", points[0]),
            ]}),
            response({"features": [feature("Peoria", "Illinois", points[1])]}),
            directions(points),
        ]
        data = {"start": "Springfield, IL", "finish": "Peoria, IL"}
        self.assertEqual(self.post(data).status_code, 200)
        self.assertEqual(self.post(data).status_code, 200)
        self.assertEqual(self.request.call_count, 3)
        self.assertEqual(self.request.call_args.kwargs["json"]["coordinates"], points)

    def test_invalid_inputs_fail_before_external_requests(self):
        for start in ("Toronto, ON", "Dallas, Texas", "Dallas", "", None,
                      {"latitude": -15, "longitude": -99}, {"latitude": 30}):
            with self.subTest(start=start):
                self.assertEqual(self.post({"start": start, "finish": "Dallas, TX"}).status_code, 400)
        self.request.assert_not_called()

    def test_non_us_road_endpoint_rejected(self):
        self.request.return_value = directions([[-79.38, 43.65], [-79, 43]], country=34)
        result = self.post({
            "start": {"latitude": 43.65, "longitude": -79.38},
            "finish": {"latitude": 43, "longitude": -79},
        })
        self.assertEqual(result.status_code, 422)

    def test_unknown_city(self):
        self.request.return_value = response({"features": []})
        result = self.post({"start": "Not a real city, IL", "finish": "Chicago, IL"})
        self.assertEqual(result.status_code, 422)
        self.request.assert_called_once()

    @override_settings(ORS_API_KEY="")
    def test_missing_configuration(self):
        self.assertEqual(self.post().status_code, 503)
        self.request.assert_not_called()

    def test_errors_are_not_cached_and_do_not_leak_provider_details(self):
        self.request.side_effect = [
            requests.Timeout("test-key"),
            response({"error": "test-key"}, 429),
            response({"features": []}),
            response({"features": [{"invalid": "test-key"}]}),
        ]
        for status in [504, 503, 422, 502]:
            result = self.post()
            self.assertEqual(result.status_code, status)
            self.assertNotIn("test-key", str(result.json()))
