# Fuel Route Planner

Django REST API for planning fuel stops on US driving routes. The project
currently supports station imports, coordinate matching and a health check.
Route planning is pending.

## Local setup

Use Python 3.12 and uv. From a fresh checkout, install the dependencies
and create a local settings file.

```sh
uv sync
cp .env.example .env
uv run python -c "import secrets; print(secrets.token_urlsafe(50))"
```

Set `DJANGO_SECRET_KEY` in `.env` to the generated value. Keep debug mode
enabled only for local development.

```sh
uv run python manage.py migrate
```

## Import fuel prices

Place the assessment CSV in `data/` (the original file is ignored by Git)
or pass its location directly to the command.

```sh
uv run python manage.py import_fuel_prices data/fuel-prices-for-be-assessment.csv
```

The importer uses the OPIS truck stop ID to identify each US station. It skips
Canadian rows, trims whitespace and stores prices in USD per gallon with eight
decimal places. The CSV has no timestamps, so the importer assumes the lowest
price listed for each ID is available. If several rows share that price, it
keeps the first one.

The supplied file has 8,151 rows. After skipping 620 Canadian rows and merging
905 duplicates, the import yields 6,626 US stations. Of those, 487 have more
than one listed price.

Reimporting updates the stations included in the new file, even if prices rise.
Stations absent from the file stay in the database. The command validates the
file before writing, so a bad row leaves the previous data intact. It makes no
network calls. A price change preserves existing coordinates. Changes to
the station name or address invalidate the old location.

## Match station coordinates

Run this offline after importing prices.

```sh
uv run python manage.py match_stations
```

The bundled [station directory](data/pilot_locations.csv) contains 108 points
in 34 states from the [Pilot network](https://locations.pilotflyingj.com/).
Each row links to the operator's listing. The supplied prices match all 108
points by store number, city and state. The remaining 6,518 stations have
no saved coordinates. This sample supports development and testing. It
does not provide nationwide coverage.

The matcher treats Pilot, Flying J and One9 as a shared network for numbered
stores. If either record omits the store number, the normalized name must be
unique in that city and state in both datasets. These name matches are less
certain. If different stations claim identical coordinates, only a single
uncontested store-number match can keep that point. Each saved point records
its source and method. Ambiguous entries stay unmatched.

### Expand coverage

For a larger directory, use the optional [DuckDB](https://duckdb.org/)
export of [Overture Maps Places](https://docs.overturemaps.org/guides/places/).
This step needs internet access and may transfer a large amount of data.
The SQL targets the contiguous US and pins the 2026-12-16.0 release.
If that release is retired, update the S3 path and source label together.
The export accepts both ISO regions such as `US-TX` and abbreviations
such as `TX`. It prints the directory size before writing the file.

```sh
duckdb < scripts/export_places.sql
uv run python manage.py match_stations --places data/overture_places.csv --dry-run
```

The preview reports match coverage without writing to the database. A sparse
directory can make a common brand look unique within a city. Review coverage
and inspect ambiguous cities before saving the matches.

```sh
uv run python manage.py match_stations --places data/overture_places.csv
```

You can also provide another CSV with the same columns as the bundled
directory. Use two-letter state codes, decimal degrees and a source URL or
record identifier. Each successful run rebuilds the location table from
the bundled directory and the extra file supplied on that run. Pass
`--places` again to retain the extra coverage. The operator's own listings
take precedence. Review the reported count before using the results.

### Measured coverage

The December 2026 export yielded 237,238 places. Combined with the operator
directory, it matched 2,615 of 6,626 US stations (39.47%) across 48 states.
Of these, 209 matched by store number and 2,406 by unique name within the
city and state. The other 4,011 stations have no coordinates.

The match rate measures coverage, not location accuracy. Overture and the
operator directory independently matched 78 of the same stations. For 76
of those, the points were within 0.1 mile of each other. That comparison
only covers the Pilot network. Coverage varies by region, and a match in
every state does not guarantee a reachable stop every 500 driving miles.

## Verify the API

Start the development server with `uv run python manage.py runserver`.
Send a GET request from Postman or use curl.

```sh
curl http://127.0.0.1:8000/api/v1/health/
```

Expect HTTP 200 and `{"status":"ok"}`. This checks that Django can serve
requests without contacting a database or a routing service.

Run the tests with `uv run python manage.py test`.
