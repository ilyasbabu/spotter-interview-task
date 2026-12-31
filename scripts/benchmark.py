"""Run the Django planner in process and count actual outbound HTTP requests."""

import argparse
import os
from statistics import median
from time import perf_counter
from unittest.mock import patch

import django
import requests
from django.test import Client
from django.urls import reverse


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("start", help='US city and state, e.g. "Chicago, IL"')
    parser.add_argument("finish", help='US city and state, e.g. "Dallas, TX"')
    args = parser.parse_args()

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    django.setup()
    client = Client(HTTP_HOST="localhost")
    url = reverse("route-plan")

    def measure():
        start = perf_counter()
        result = client.post(url, vars(args), content_type="application/json")
        elapsed = (perf_counter() - start) * 1000
        if result.status_code != 200:
            raise SystemExit(f"HTTP {result.status_code} {result.json()}")
        return result, elapsed

    # Forward the first request to the real provider. For repeats, block
    # cache misses so a regression can't burn through the provider quota.
    with patch("requests.request", wraps=requests.request) as network:
        result, first = measure()
        calls = network.call_count
    summary = result.json()["summary"]
    print(f'{summary["distance_miles"]} mi, {summary["total_fuel_stops"]} stops, '
          f'${summary["total_money_spent"]} spent at stops')
    print(f"First plan {first:.1f} ms, {calls} provider call{'s' if calls != 1 else ''}")
    if calls > 3:
        raise SystemExit("Provider call budget exceeded")

    with patch("requests.request", side_effect=SystemExit("Unexpected provider call on repeat")):
        times = [measure()[1] for _ in range(10)]
    print(f"Cached median {median(times):.1f} ms over 10 repeats, 0 provider calls")


if __name__ == "__main__":
    main()
