from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase

from .matching import Place, match_locations, resolve_collisions
from .models import FuelStation, StationLocation


def station(pk=1, name="Pilot Travel Centers #123"):
    return FuelStation(opis_id=pk, name=name, city="Big Cabin", state="OK")


def place(name="Pilot #123", city="Big Cabin", state="OK"):
    return Place(name, city, state, 36.57, -95.22, "test")


class MatchingTests(SimpleTestCase):
    def test_store_id_matches_across_network_brands_and_spacing(self):
        result = match_locations([station()], [place("One9 Dealer #0123", "BIG CABIN")])
        self.assertEqual(result[1].method, StationLocation.Method.STORE)

    def test_rejects_wrong_location_or_number(self):
        for candidate in [place(state="TX"), place(city="Tulsa"), place("Pilot #124")]:
            with self.subTest(candidate=candidate):
                self.assertFalse(match_locations([station()], [candidate]))

    def test_name_must_be_unique_on_both_sides(self):
        first = station(1, "LOVES TRAVEL STOP #19")
        second = station(2, "LOVES TRAVEL STOP #20")
        candidate = place("Love's")
        result = match_locations([first], [candidate])
        self.assertEqual(result[1].method, StationLocation.Method.NAME)
        self.assertFalse(match_locations([first, second], [candidate]))
        self.assertFalse(match_locations([first], [candidate, candidate]))

    def test_conflicting_points_for_same_store_are_not_accepted(self):
        self.assertFalse(match_locations([station()], [place(), place()]))

    def test_directory_aliases_do_not_hide_ambiguity(self):
        stop = station(name="LOVES TRAVEL STOPS #450")
        stop.city = "Saint Elmo"
        candidate = place("Love's Travel Stops and Country Stores", city="St. Elmo")
        self.assertEqual(
            match_locations([stop], [candidate])[1].method, StationLocation.Method.NAME
        )
        alternate = place("Love's Country Store", city="St Elmo")
        self.assertFalse(match_locations([stop], [candidate, alternate]))

    def test_store_number_still_wins_over_brand_alias(self):
        stop = station(name="ALLSUPS CONVENIENCE STORE #99")
        self.assertFalse(match_locations([stop], [place("Allsup's #12")]))
        result = match_locations([stop], [place("Allsup's #99")])
        self.assertEqual(result[1].method, StationLocation.Method.STORE)

    def test_trailing_store_number_disambiguates_chain_branches(self):
        stations = [station(1, "Circle K #1234"), station(2, "CIRCLE K #4567")]
        places = iter([place("Circle K 1234"), place("Circle K 9999")])
        matches = match_locations(stations, places)
        self.assertEqual(list(matches), [1])
        self.assertEqual(matches[1].method, StationLocation.Method.STORE)

    def test_unnumbered_branch_keeps_direction_and_uses_unique_name(self):
        stop = station(name="TA KNOXVILLE EAST TRAVEL CENTER")
        self.assertFalse(match_locations([stop], [place("TA Knoxville West #0269")]))
        match = match_locations([stop], [place("TA Knoxville East #0123")])
        self.assertEqual(match[1].method, StationLocation.Method.NAME)

    def test_numbered_store_takes_precedence_at_shared_coordinates(self):
        stations = [station(1, "Pilot #432"), station(2, "Flying J #739")]
        matches = match_locations(stations, [place("Pilot"), place("Pilot #739")])
        self.assertEqual(list(resolve_collisions(matches)), [2])

    def test_equal_evidence_at_shared_coordinates_is_unresolved(self):
        stations = [station(1, "Pilot #432"), station(2, "Flying J #739")]
        for places in (
            [place("Pilot"), place("Flying J")],
            [place("Pilot #432"), place("Flying J #739")],
        ):
            matches = match_locations(stations, places)
            self.assertEqual(len(matches), 2)
            self.assertFalse(resolve_collisions(matches))


class LocationImportTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.prices = Path(directory.name) / "prices.csv"
        self.extra = Path(directory.name) / "places.csv"
        self.load_prices()

    def load_prices(self, price="3.599", city="Amarillo"):
        self.prices.write_text(
            "OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price\n"
            f"7733,FLYING J TRAVEL PLAZA #723,I-40,{city},TX,1,{price}\n"
            "7,Stop A,I-44,Big Cabin,OK,1,3.239\n"
        )
        call_command("import_fuel_prices", str(self.prices), stdout=StringIO())

    def test_bundled_directory_is_repeatable_and_skips_unknown_stations(self):
        for _ in range(2):
            call_command("match_stations", stdout=StringIO())
            location = StationLocation.objects.get()
            self.assertEqual(location.station_id, 7733)
            self.assertAlmostEqual(location.latitude, 35.1937863)
            self.assertAlmostEqual(location.longitude, -101.7234389)
            self.assertIn("locations.pilotflyingj.com", location.source)

    def test_default_places_include_non_pilot_stations_and_can_be_replaced(self):
        FuelStation.objects.filter(pk=7).update(name="QUIKTRIP #7191", city="Effingham", state="IL")
        call_command("match_stations", stdout=StringIO())
        match = StationLocation.objects.get(pk=7)
        self.assertTrue(match.source.startswith("overture:"))
        self.assertAlmostEqual(match.latitude, 39.14208, places=4)
        self.assertEqual(match.method, StationLocation.Method.NAME)

        self.extra.write_text("name,city,state,latitude,longitude,source\n")
        call_command("match_stations", places=self.extra, stdout=StringIO())
        self.assertFalse(StationLocation.objects.filter(pk=7).exists())
        self.assertTrue(StationLocation.objects.filter(pk=7733).exists())

    def test_price_change_retains_location_but_city_change_invalidates_it(self):
        call_command("match_stations", stdout=StringIO())
        self.load_prices(price="4.299")
        self.assertTrue(StationLocation.objects.filter(station_id=7733).exists())
        self.load_prices(city="Austin")
        self.assertFalse(StationLocation.objects.exists())

    def test_preview_reports_coverage_without_writing(self):
        output = StringIO()
        call_command("match_stations", dry_run=True, stdout=output)
        self.assertIn("1 of 2 stations (50.00%)", output.getvalue())
        self.assertFalse(StationLocation.objects.exists())

    def test_extra_places_and_invalid_coordinates(self):
        header = "name,city,state,latitude,longitude,source\n"
        self.extra.write_text(
            header
            + "Stop A,Big Cabin,ok,36.57,-95.22,test\n"
            + "Flying J #723,Amarillo,TX,35.2,-101.7,secondary\n"
        )
        call_command("match_stations", places=self.extra, stdout=StringIO())
        self.assertEqual(StationLocation.objects.count(), 2)
        self.assertEqual(StationLocation.objects.get(pk=7).source, "test")
        self.assertIn("pilotflyingj.com", StationLocation.objects.get(pk=7733).source)
        for coordinates in ["0,0", "-95.22,36.57", "nan,-95.22"]:
            self.extra.write_text(header + f"Stop A,Big Cabin,OK,{coordinates},test\n")
            with self.assertRaisesMessage(CommandError, "invalid coordinates"):
                call_command("match_stations", places=self.extra, stdout=StringIO())
            self.assertEqual(StationLocation.objects.count(), 2)
