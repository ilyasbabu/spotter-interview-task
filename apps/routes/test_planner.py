import json
import re
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from .locations import city_directory
from .services.fuel_optimizer import MPG, RANGE_MILES
from .tests import directions


class PlannerPageTests(SimpleTestCase):
    @patch("requests.request")
    def test_local_city_suggestions_and_form_need_no_external_services(self, network):
        page = self.client.get("/")
        self.assertEqual(reverse("planner"), "/")
        self.assertTemplateUsed(page, "routes/planner.html")
        self.assertContains(page, 'action="{}"'.format(reverse("route-plan")))
        self.assertContains(page, 'name="csrfmiddlewaretoken"')
        self.assertContains(page, 'role="combobox"', count=2)
        self.assertContains(page, f"{RANGE_MILES} mi range")
        self.assertContains(page, f"{MPG} mpg")
        self.assertContains(page, f"{RANGE_MILES // MPG} gal tank")
        cities = page.context["cities"]
        self.assertEqual(len(cities), len(city_directory()))
        self.assertIn("St. Louis, MO", cities)
        self.assertIn("Chicago, IL", cities)
        self.assertIn("Dallas, TX", cities)
        self.assertIn("Milwaukee, WI", cities)
        network.assert_not_called()

    def test_planner_is_read_only(self):
        self.assertEqual(self.client.post(reverse("planner")).status_code, 405)

    def test_expired_map_links_back_to_planner(self):
        url = reverse("route-map", args=[uuid4()])
        response = self.client.get(url)
        self.assertContains(response, 'href="/">Plan another trip', status_code=404)


@override_settings(ORS_API_KEY="test-routing-key")
class PlannerFlowTests(TestCase):
    @patch("apps.routes.services.routing.requests.request")
    def test_signed_in_browser_can_open_a_sample_route_and_return(self, network):
        cache.clear()
        self.addCleanup(cache.clear)
        client = Client(enforce_csrf_checks=True, HTTP_HOST="localhost:8000")
        client.force_login(get_user_model().objects.create_user("driver"))
        page = client.get(reverse("planner"))
        html = page.content.decode()
        self.assertNotIn("test-routing-key", html)
        start, finish = re.findall(r'data-start="([^"]+)" data-finish="([^"]+)"', html)[1]
        token = page.context["csrf_token"]
        network.return_value = directions([[-87.6298, 41.87811], [-87.90647, 43.0389]], miles=85)
        response = client.post(
            reverse("route-plan"),
            json.dumps({"start": start, "finish": finish}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=str(token),
        )
        self.assertEqual(response.status_code, 200)
        plan = response.json()
        self.assertEqual(plan["fuel_stops"], [])
        self.assertEqual(plan["summary"]["total_money_spent"], "0.00")
        result = client.get(plan["map_url"])
        self.assertContains(result, "Plan another trip")
        self.assertContains(result, 'href="{}"'.format(reverse("planner")))
        self.assertContains(result, "No fuel stops needed")
        network.assert_called_once()
