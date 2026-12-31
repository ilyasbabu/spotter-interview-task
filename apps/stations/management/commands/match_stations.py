import csv
from pathlib import Path

from django.conf import settings
from django.core.management import BaseCommand, CommandError
from django.db import transaction

from apps.stations.matching import Place, match_locations, resolve_collisions
from apps.stations.models import FuelStation, StationLocation


def within_us_bounds(state, lat, lon):
    """Coarse bounds to reject placeholders and swapped coordinates."""
    if state == "AK":
        return 51 <= lat <= 72 and (-180 <= lon <= -129 or 172 <= lon <= 180)
    if state == "HI":
        return 18 <= lat <= 23 and -161 <= lon <= -154
    return 24 <= lat <= 50 and -125 <= lon <= -66


def read_places(path):
    columns = {"name", "city", "state", "latitude", "longitude", "source"}
    try:
        with path.open(encoding="utf-8-sig", newline="") as file:
            rows = csv.DictReader(file, strict=True)
            if not columns.issubset(rows.fieldnames or []):
                raise CommandError(f"{path}: expected {', '.join(sorted(columns))}")
            for row in rows:
                if None in row or not all((row[k] or "").strip() for k in columns):
                    raise CommandError(f"{path} line {rows.line_num}: incomplete row")
                values = {key: row[key].strip() for key in columns}
                values["state"] = values["state"].upper()
                try:
                    lat = float(values["latitude"])
                    lon = float(values["longitude"])
                    if not within_us_bounds(values["state"], lat, lon):
                        raise ValueError
                except ValueError as exc:
                    raise CommandError(
                        f"{path} line {rows.line_num}: invalid coordinates"
                    ) from exc
                values.update(latitude=lat, longitude=lon)
                yield Place(**values)
    except (OSError, UnicodeError, csv.Error) as exc:
        raise CommandError(f"Cannot read {path}: {exc}") from exc


class Command(BaseCommand):
    help = "Rebuild station locations from operator listings and a places directory."

    def add_arguments(self, parser):
        parser.add_argument(
            "--places", type=Path, default=settings.BASE_DIR / "data" / "station_places.csv",
            help="Use this CSV in place of the bundled Overture directory",
        )
        parser.add_argument(
            "--dry-run", action="store_true", help="Report coverage without saving matches"
        )

    def handle(self, *args, **options):
        stations = list(FuelStation.objects.all())
        if not stations:
            raise CommandError("Run import_fuel_prices before matching stations.")
        directory = settings.BASE_DIR / "data" / "pilot_locations.csv"
        matches = match_locations(stations, read_places(Path(options["places"])))
        # A secondary directory must not displace the operator's own location.
        matches.update(match_locations(stations, read_places(directory)))
        matches = resolve_collisions(matches)
        if not matches:
            raise CommandError("No matches. Existing locations were left unchanged.")

        if not options["dry_run"]:
            with transaction.atomic():
                StationLocation.objects.all().delete()
                StationLocation.objects.bulk_create(list(matches.values()))

        numbered = sum(m.method == StationLocation.Method.STORE for m in matches.values())
        states = {m.station.state for m in matches.values()}
        coverage = len(matches) / len(stations)
        prefix = "Dry run. " if options["dry_run"] else ""
        self.stdout.write(
            f"{prefix}Matched {len(matches)} of {len(stations)} stations "
            f"({coverage:.2%}) across {len(states)} states. "
            f"{numbered} by store number, {len(matches) - numbered} by unique name, "
            f"{len(stations) - len(matches)} unresolved."
        )
