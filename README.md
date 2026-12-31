# Fuel Route Planner

Django REST API for planning fuel stops on US driving routes. The plan
endpoint returns an interactive map link, route geometry, fuel purchases
and estimated costs.
The preview endpoint lists all nearby stations in driving order.

## Local setup

Use Python 3.12 and uv. From a fresh checkout, install the dependencies
and create a local settings file.

```sh
uv sync
cp .env.example .env
uv run python -c "import secrets; print(secrets.token_urlsafe(50))"
```

Set `DJANGO_SECRET_KEY` in `.env` to the generated value. Keep debug mode
enabled only for local development. For live routes, add a free
[HeiGIT API key](https://account.heigit.org/) as `ORS_API_KEY` in the same
file. The import commands and automated tests run offline without this key.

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

With the supplied prices, expect **2,615 matched stations across 48 states**.
The command uses two bundled directories. The [Pilot operator listings](data/pilot_locations.csv)
provide 108 locations and take priority. A [filtered Overture Places extract](data/station_places.csv)
adds the remaining 2,507 matches. It includes all 10,205 candidate records
for the assessment's station keys, including competing matches. See the
[source notes and licenses](data/README.md) and [Foursquare notice](data/licenses/Foursquare-NOTICE.txt).

The matcher treats Pilot, Flying J and One9 as a shared network for numbered
stores. If either record omits the store number, the normalized name must be
unique in that city and state in both datasets. These name matches are less
certain. If different stations claim identical coordinates, only a single
uncontested store-number match can keep that point. Each saved point records
its source and method. Ambiguous entries stay unmatched.

### Refresh the directory (optional)

To refresh the source data or match a different price file, use the [DuckDB](https://duckdb.org/)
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
record identifier. Each successful run rebuilds the location table.
`--places` replaces the bundled Overture extract for that run and keeps
the operator's own listings. Omit it to restore the default directories.

### Measured coverage

The December 2026 export yielded 237,238 places. Combined with the operator
directory, it matched 2,615 of 6,626 US stations (39.47%) across 48 states.
Of these, 209 matched by store number and 2,406 by unique name within the
city and state. The other 4,011 stations have no coordinates.

Overture and the operator directory independently matched 78 of the same stations. For 76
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

### Measure plan performance

After importing and matching stations, run this with a valid routing key.
The development server can be stopped.

```sh
uv run python -m scripts.benchmark "Chicago, IL" "Dallas, TX"
```

The command times the first plan and reports its external call count.
It then measures the median of ten cached requests, blocking unexpected
provider calls. Timings cover Django request handling, database access,
planning and JSON rendering. The first request includes provider latency.
Browser rendering and the client-to-server network are excluded.

In one local run with live directions, the 968.167-mile Chicago to Dallas
route included three fuel stops and $138.63 in purchases.

| Request | Time | Provider calls |
| --- | ---: | ---: |
| First plan | 1,414 ms | 1 |
| Cached plans (median of 10) | 17 ms | 0 across all 10 |

Both cities are in the local directory. Other routes may need geocoding,
and response times vary with network conditions and route length.

## Plan fuel stops

```sh
curl -X POST http://127.0.0.1:8000/api/v1/routes/plan/ \
  -H 'Content-Type: application/json' \
  -d '{"start":"Chicago, IL","finish":"Dallas, TX"}'
```

The vehicle starts with 50 gallons and travels 10 miles per gallon. The
planner considers partial purchases and a maximum range of 500 miles.
The response includes the base route geometry, a summary and the selected
stops. Each stop includes the estimated distance from the previous stop,
arrival and departure fuel levels, purchase amount and cost.

- `total_money_spent` adds the individual receipts rounded to cents. A trip
  of 500 miles or less needs no purchases and costs $0.00 out of pocket.
- `estimated_trip_fuel_cost` includes the starting fuel actually consumed.
  The planner estimates its value using the price at the matched station
  geographically closest to the start. That value is unavailable if no
  stations have coordinates. USD amounts are decimal strings.
- The planner estimates the distance to a pump and back as twice its
  perpendicular offset. It adds this distance only for selected stops.
  The geometry shows the original driving route. The model assumes no
  safety reserve and can arrive empty. Actual access roads, road barriers
  and longer detours can change feasibility and cost.
- HTTP 422 with `insufficient_station_coverage` means there is no feasible
  sequence of stops among the available candidates under these assumptions.

The optimizer uses dynamic programming on the fixed route. Between two
consecutive purchases, an optimal plan can either leave the first station
full or reach the next one empty. Otherwise some fuel could be purchased
at the cheaper of the two stations instead. The optimizer compares these
choices across reachable stations, including the option to skip a stop.
It minimizes unrounded spend and prefers fewer stops on ties. It makes no
additional network calls.

### Open the map

In Postman, open the response's `map_url` in a browser. Select a numbered
marker or a stop in the itinerary to see the station address, gallons and
cost. **Fit route** returns to the whole trip. The drive time and blue line
describe the original route, excluding detours to the pumps.

Use **Download GeoJSON** or GET `route_geojson_url` to save the route,
endpoints and selected stations as a GeoJSON FeatureCollection. Both links
use the same snapshot of the plan, so opening them makes no additional
routing or geocoding calls. The browser loads [Leaflet](https://leafletjs.com/)
and [OpenStreetMap tiles](https://operations.osmfoundation.org/policies/tiles/)
separately. If Leaflet fails to load, the page draws a simple route overview.

If the local page appears as plain text or the map is missing, check that
`DJANGO_DEBUG=true` and `ORS_API_KEY` are on separate lines in `.env`.
Restart `runserver` after changing the file, then request a fresh plan.
The development server serves the map CSS and JavaScript automatically
with debug enabled. For deployment, keep debug off and serve Django's
collected static files through your web server.

Links last up to one hour in Django's local memory cache. A server restart
or cache eviction can expire them sooner. If a link returns 404, send the
plan request again. Use a shared cache when running multiple workers.

## Preview a route

After importing prices and matching stations, restart the server if you
edited `.env`. Send the following request or import it into Postman.

```sh
curl -X POST http://127.0.0.1:8000/api/v1/routes/preview/ \
  -H 'Content-Type: application/json' \
  -d '{"start":"Chicago, IL","finish":"Dallas, TX"}'
```

Each endpoint accepts a US city and state or a coordinate object such as
`{"latitude":41.87811,"longitude":-87.6298}`. Street addresses are outside
the preview's scope. Coordinates in the returned GeoJSON LineString are
ordered longitude first.

- The response includes `distance_miles`, `duration_seconds`, `geometry` and
  `stations`. Each station has a price in USD per gallon, a match method,
  estimated mileage from the start and a perpendicular offset in miles.
- The search includes stations within two miles of the route. It projects
  each station onto nearby segments and scales the cumulative distance to
  the provider's road mileage. The offset is a geographic distance. Road
  access and actual driving detours still need verification.
- Coordinates and [60 locally indexed cities](data/cities.csv) need one
  [openrouteservice](https://giscience.github.io/openrouteservice/api-reference/endpoints/directions/)
  call for a new route. The city coordinates are rounded from
  [Plotly's US cities dataset](https://github.com/plotly/datasets/blob/master/us-cities-top-1k.csv).
  Other cities use one [Photon](https://ask.openrouteservice.org/t/deprecating-geocoding-service-pelias-in-favour-of-photon/8276)
  lookup each. The directions response supplies the countries of the first
  and last road segments. The check applies to the endpoints only.
- Django caches successful geocoding results for 24 hours and routes for
  one hour in the server process. Repeated requests can make zero external
  calls while still reading current fuel prices in a single database query.
- Invalid requests return HTTP 400. Unresolved locations, non-US road
  endpoints and unavailable routes return 422. Provider errors, missing
  configuration or quota limits, and timeouts return 502, 503 and 504
  respectively.
