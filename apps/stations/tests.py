from decimal import Decimal
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import CommandError, call_command
from django.test import TestCase

from .models import FuelStation


HEADER = "OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price"


class FuelPriceImportTests(TestCase):
    def run_import(self, *rows, header=HEADER):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "prices.csv"
            path.write_text("\n".join([header, *rows]), encoding="utf-8-sig")
            output = StringIO()
            call_command("import_fuel_prices", str(path), stdout=output)
            return output.getvalue()

    def test_filters_canadian_rows_and_preserves_price_precision(self):
        output = self.run_import(
            '7, Stop A ,"I-44, EXIT 283",Big Cabin, ok ,307,3.00733333',
            "8,Stop B,Highway 1,Calgary,AB,308,2.999",
        )
        station = FuelStation.objects.get()
        self.assertEqual(station.opis_id, 7)
        self.assertEqual(station.name, "Stop A")
        self.assertEqual(station.address, "I-44, EXIT 283")
        self.assertEqual(station.state, "OK")
        self.assertEqual(station.retail_price, Decimal("3.00733333"))
        self.assertIn("Skipped 1 Canadian row.", output)

    def test_uses_lowest_price_per_id_even_when_names_differ(self):
        output = self.run_import(
            "7,Old Name,I-44,Big Cabin,OK,307,3.999",
            "7,New Name,I-44,Big Cabin,OK,307,2.999",
            "7,Other Name,I-44,Big Cabin,OK,307,3.299",
            "9,Stop C,I-94,Tomah,WI,420,3.299",
            "9,Stop C,I-94,Tomah,WI,420,3.299",
        )
        self.assertEqual(FuelStation.objects.count(), 2)
        station = FuelStation.objects.get(pk=7)
        self.assertEqual(station.name, "New Name")
        self.assertEqual(station.retail_price, Decimal("2.999"))
        self.assertIn("Merged 3 duplicate rows", output)
        self.assertIn("1 station had conflicting prices", output)

    def test_reimport_updates_prices_without_duplicating_or_deleting_stations(self):
        row = "7,Stop A,I-44,Big Cabin,OK,307,2.999"
        self.run_import(row, "9,Stop C,I-94,Tomah,WI,420,3.299")
        self.run_import(row)
        self.run_import("7,Stop A,I-44,Big Cabin,OK,307,3.499")
        self.assertEqual(FuelStation.objects.count(), 2)
        self.assertEqual(FuelStation.objects.get(pk=7).retail_price, Decimal("3.499"))

    def test_invalid_row_leaves_database_unchanged(self):
        self.run_import("7,Stop A,I-44,Big Cabin,OK,307,2.999")
        for price in ["0", "-3.00", "NaN", "bad", "3.000000001", ""]:
            with (
                self.subTest(price=price),
                self.assertRaisesMessage(CommandError, "Line 3"),
            ):
                self.run_import(
                    "7,Stop A,I-44,Big Cabin,OK,307,3.999",
                    f"9,Stop C,I-94,Tomah,WI,420,{price}",
                )
        self.assertEqual(FuelStation.objects.get().retail_price, Decimal("2.999"))

    def test_rejects_missing_headers_and_malformed_rows(self):
        with self.assertRaisesMessage(CommandError, "Missing CSV columns"):
            self.run_import(header="State,City")
        with self.assertRaisesMessage(CommandError, "wrong number of columns"):
            self.run_import("7,Stop A,I-44")
        with self.assertRaisesMessage(CommandError, "unknown state"):
            self.run_import("7,Stop A,I-44,Big Cabin,ZZ,307,3.499")
