# Fuel Route Planner

Django REST API for planning fuel stops on US driving routes. The project
currently supports station imports and a health check. Route planning is pending.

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

Pass the path to the assessment CSV. The file can stay outside the repository.

```sh
uv run python manage.py import_fuel_prices ~/Downloads/fuel-prices-for-be-assessment.csv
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
network calls. Coordinates will be matched separately.

## Verify the API

Start the development server with `uv run python manage.py runserver`.
Send a GET request from Postman or use curl.

```sh
curl http://127.0.0.1:8000/api/v1/health/
```

Expect HTTP 200 and `{"status":"ok"}`. This checks that Django can serve
requests without contacting a database or a routing service.

Run the tests with `uv run python manage.py test`.
