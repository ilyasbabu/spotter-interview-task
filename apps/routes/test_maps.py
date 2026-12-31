import json
from unittest.mock import patch
from urllib.parse import urlsplit

from django.contrib.staticfiles import finders
from django.core.cache import cache
from django.templatetags.static import static
from django.urls import reverse
from rest_framework.test import APITestCase

from apps.stations.models import FuelStation

from .locations import Point
from .services.routing import Route
from .tests import add_station


class RouteMapTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.client.defaults["HTTP_HOST"] = "localhost:8000"

    def plan(self, miles=800, start="Chicago, IL"):
        route = Route([Point(-100.0, 35.0), Point(-99.0, 35.0)], miles, 7200)
        with patch("apps.routes.views.get_route", return_value=route):
            result = self.client.post(
                reverse("route-plan"), {"start": start, "finish": "Dallas, TX"},
                format="json",
            )
        self.assertEqual(result.status_code, 200)
        return result.json()

    def test_links_are_absolute_and_snapshot_does_not_refetch_route_or_prices(self):
        add_station(1, -99.5, 35.01)
        plan = self.plan()
        self.assertTrue(plan["map_url"].startswith("http://localhost:8000/maps/"))
        FuelStation.objects.update(name="Updated name", retail_price="7")
        with patch("requests.request") as network, self.assertNumQueries(0):
            page = self.client.get(plan["map_url"])
            download = self.client.get(plan["route_geojson_url"])
        network.assert_not_called()
        self.assertContains(page, "Chicago, IL")
        self.assertContains(page, "Stop 1")
        self.assertNotContains(page, "Updated name")
        self.assertContains(page, plan["summary"]["total_money_spent"])
        self.assertIn("no-store", page["Cache-Control"])
        self.assertEqual(download["Content-Type"], "application/geo+json")
        self.assertIn("attachment", download["Content-Disposition"])
        collection = download.json()
        self.assertEqual(collection["type"], "FeatureCollection")
        features = collection["features"]
        self.assertEqual(
            [f["properties"]["kind"] for f in features],
            ["route", "start", "fuel_stop", "finish"],
        )
        self.assertEqual(features[0]["geometry"], plan["geometry"])
        self.assertEqual(features[1]["geometry"]["coordinates"], [-100, 35])
        self.assertEqual(features[2]["geometry"]["coordinates"], [-99.5, 35.01])
        self.assertEqual(features[-1]["geometry"]["coordinates"], [-99, 35])
        self.assertEqual(features[2]["properties"]["cost"], plan["fuel_stops"][0]["cost"])

    def test_route_preview_can_run_before_the_local_map_library(self):
        plan = self.plan(100)
        page = self.client.get(plan["map_url"])
        self.assertContains(page, "Loading route…")
        self.assertNotContains(page, "cdn.jsdelivr.net")
        script = "routes/vendor/leaflet/leaflet.js"
        style = "routes/vendor/leaflet/leaflet.css"
        for asset in ("routes/map.js", script, style):
            self.assertIsNotNone(finders.find(asset), asset)
        self.assertContains(page, f'src="{static("routes/map.js")}"')
        self.assertContains(page, f'data-leaflet-js="{static(script)}"')
        self.assertContains(page, f'data-leaflet-css="{static(style)}"')
        self.assertNotContains(page, f'src="{static(script)}"')
        self.assertNotContains(page, f'href="{static(style)}"')

    def test_short_route_with_coordinates_and_no_stops(self):
        plan = self.plan(100, {"latitude": 35, "longitude": -100})
        page = self.client.get(plan["map_url"])
        self.assertContains(page, "35.0000, -100.0000")
        self.assertContains(page, "No fuel stops needed")
        self.assertContains(page, "Unavailable")
        self.assertEqual(len(self.client.get(plan["route_geojson_url"]).json()["features"]), 3)

    def test_expired_or_missing_snapshots_do_not_call_provider(self):
        plan = self.plan(100)
        cache.clear()
        with patch("requests.request") as network:
            self.assertContains(
                self.client.get(plan["map_url"]), "Map unavailable", status_code=404
            )
            self.assertEqual(self.client.get(plan["route_geojson_url"]).status_code, 404)
        network.assert_not_called()

    def test_station_names_cannot_close_embedded_json(self):
        add_station(1, -99.5, 35.01)
        name = '</script><script>alert("station")</script>'
        FuelStation.objects.update(name=name)
        plan = self.plan()
        page = self.client.get(urlsplit(plan["map_url"]).path)
        html = page.content.decode()
        self.assertNotIn(name, html)
        payload = html.split('<script id="trip" type="application/json">')[1].split("</script>")[0]
        self.assertEqual(json.loads(payload)["fuel_stops"][0]["name"], name)
