import csv
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.template.defaultfilters import pluralize

from apps.stations.models import FuelStation, StationLocation

US_STATES = set(
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO "
    "MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split()
)
CANADIAN_PROVINCES = set("AB BC MB NB NL NS NT NU ON PE QC SK YT".split())
CSV_FIELDS = {
    "OPIS Truckstop ID": "opis_id",
    "Truckstop Name": "name",
    "Address": "address",
    "City": "city",
    "State": "state",
    "Rack ID": "rack_id",
    "Retail Price": "retail_price",
}


class Command(BaseCommand):
    help = "Import US fuel stations, keeping the lowest price per OPIS ID in the file."

    def add_arguments(self, parser):
        parser.add_argument("csv_path", type=Path)

    def handle(self, *args, **options):
        try:
            with options["csv_path"].open(encoding="utf-8-sig", newline="") as source:
                self.import_prices(csv.DictReader(source, strict=True))
        except (OSError, UnicodeError, csv.Error) as exc:
            raise CommandError(f"Cannot read fuel prices: {exc}") from exc

    def import_prices(self, reader):
        headers = reader.fieldnames or []
        missing = CSV_FIELDS.keys() - headers
        if missing:
            raise CommandError(f"Missing CSV columns: {', '.join(sorted(missing))}")
        if len(headers) != len(set(headers)):
            raise CommandError("Duplicate CSV column names.")

        stations = {}
        conflicts = set()
        total = skipped = 0
        for row in reader:
            total += 1
            if None in row or None in row.values():
                raise CommandError(f"Line {reader.line_num}: wrong number of columns")
            fields = {field: row[column].strip() for column, field in CSV_FIELDS.items()}
            fields["state"] = fields["state"].upper()
            if fields["state"] in CANADIAN_PROVINCES:
                skipped += 1
                continue
            if fields["state"] not in US_STATES:
                raise CommandError(
                    f"Line {reader.line_num}: unknown state {fields['state']!r}"
                )

            station = FuelStation(**fields)
            try:
                # The input may repeat an ID. Validate values without querying each ID.
                station.full_clean(validate_unique=False)
            except ValidationError as exc:
                raise CommandError(f"Line {reader.line_num}: {exc.message_dict}") from exc

            previous = stations.get(station.opis_id)
            if previous and previous.retail_price != station.retail_price:
                conflicts.add(station.opis_id)
            if previous is None or station.retail_price < previous.retail_price:
                stations[station.opis_id] = station

        if not stations:
            raise CommandError("No US stations found in the file.")

        self.save_stations(stations)
        duplicates = total - skipped - len(stations)
        summary = (
            f"Imported {len(stations)} US station{pluralize(stations)} "
            f"from {total} row{pluralize(total)}. "
            f"Skipped {skipped} Canadian row{pluralize(skipped)}. "
            f"Merged {duplicates} duplicate row{pluralize(duplicates)}. "
            f"{len(conflicts)} station{pluralize(conflicts)} had conflicting prices."
        )
        self.stdout.write(self.style.SUCCESS(summary))

    @staticmethod
    @transaction.atomic
    def save_stations(stations):
        # A price change is safe, but a changed identity requires a fresh match.
        located = FuelStation.objects.filter(location__isnull=False)
        changed = [
            old.pk for old in located
            if old.pk in stations and any(
                getattr(old, field) != getattr(stations[old.pk], field)
                for field in ("name", "address", "city", "state")
            )
        ]
        if changed:
            StationLocation.objects.filter(station_id__in=changed).delete()
        FuelStation.objects.bulk_create(
            list(stations.values()),
            update_conflicts=True,
            unique_fields=["opis_id"],
            update_fields=[field for field in CSV_FIELDS.values() if field != "opis_id"],
        )
