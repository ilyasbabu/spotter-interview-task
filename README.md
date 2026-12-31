# Fuel Route Planner

A Django REST API that finds cost-effective fuel stops along a US driving
route. Send a start and finish to `POST /api/v1/routes/plan/` to get an
interactive map, the gallons to buy at each stop and the total spent.

[Browser demo](#try-it-in-the-browser) · [Postman collection](postman/FuelRoute.postman_collection.json) · [Example response](#example-response) · [How it works](#how-it-works) · [Station data](docs/stations.md)

## Quick start

Use Python 3.12, [uv](https://docs.astral.sh/uv/) and the assessment CSV.
The project uses Django, Django REST Framework and SQLite.

```sh
git clone https://github.com/ilyasbabu/spotter-interview-task.git
cd spotter-interview-task
uv sync
cp -n .env.example .env
uv run python -c "import secrets; print(secrets.token_urlsafe(50))"
```

In `.env`, set `DJANGO_SECRET_KEY` to the generated value. Set `ORS_API_KEY`
to a free [HeiGIT API key](https://account.heigit.org/) for live routing.
Keep each setting on its own line and use `DJANGO_DEBUG=true` only for local
development. The routing key stays on the server.

Place the original assessment CSV at `data/fuel-prices-for-be-assessment.csv`
or pass its path to the import command. Git ignores the original file,
the local database and `.env`.

```sh
uv run python manage.py migrate
uv run python manage.py import_fuel_prices data/fuel-prices-for-be-assessment.csv
uv run python manage.py match_stations
uv run python manage.py runserver
```

Expect 6,626 US stations and **2,615 coordinate matches across 48 states**.
The bundled directories support offline matching. See the
[import and coverage guide](docs/stations.md) and [data licenses](data/README.md).

### Try it in the browser

Open [FuelRoute](http://127.0.0.1:8000/) and select **Chicago → Dallas**
to fill in both locations. Click **Plan my route** to open the interactive
map. Choose **Plan another trip** and try **Chicago → Milwaukee** for a
short drive with no fuel purchases.

You can also enter any US city and state. The form offers suggestions from
the local city directory as you type. Use the arrow keys and Enter to select
one, or type a location such as `Madison, WI`. The form sends a single JSON
request to the same plan endpoint used by Postman, then opens its `map_url`.
The illustration on the form is a local SVG. Loading the form, typing and
swapping cities make no routing or geocoding calls.

### Try it with curl

In a second terminal, send a route request and print the map link and costs.

```sh
curl -sS http://127.0.0.1:8000/api/v1/routes/plan/ \
  -H 'Content-Type: application/json' \
  -d '{"start":"Chicago, IL","finish":"Dallas, TX"}' \
  | python3 -c 'import json,sys; p=json.load(sys.stdin); print(p.get("map_url", "")); print(json.dumps(p.get("summary", p), indent=2))'
```

Open `map_url` in a browser. Select a numbered marker to inspect the station,
price and gallons to buy. **Fit route** restores the full trip.
**Download GeoJSON** saves the route and stop coordinates.

### Try it with Postman

Import [FuelRoute.postman_collection.json](postman/FuelRoute.postman_collection.json).
The collection uses `baseUrl = http://127.0.0.1:8000`. Change it without
a trailing slash if your server uses a different port.

| Request | What to look for |
| --- | --- |
| 01 Health check | HTTP 200 and `{"status":"ok"}`. Works without a routing key. |
| 02 Plan Chicago to Dallas | Open `map_url` in a browser. The tests check tank limits and receipt totals. |
| 03 Map page and 04 Download route GeoJSON | Run 02 first. It saves both URLs and the selected station IDs for these checks. |
| 05 Preview nearby stations | Compare all nearby candidates with the selected purchases in 02. |
| 06 Short trip by coordinates | Chicago to Milwaukee consumes fuel but requires no purchases. |
| 07–09 Validation | An unsupported province, equivalent locations and a missing destination each return HTTP 400. |

Run both folders in order for all nine requests. The included tests check
response data and status codes. The three expected validation errors count
as passes when the API rejects the inputs correctly.

## API reference

| Method | Path | Result |
| --- | --- | --- |
| GET | `/` | Browser trip planner with city suggestions and sample routes |
| GET | `/api/v1/health/` | Service status |
| POST | `/api/v1/routes/plan/` | Map links, trip summary, vehicle, purchases and route geometry |
| POST | `/api/v1/routes/preview/` | Distance, duration, geometry and all candidate stations in driving order |
| GET | `/maps/<uuid>/` | HTML itinerary and interactive map for a saved plan |
| GET | `/maps/<uuid>/route.geojson` | GeoJSON FeatureCollection with the line, endpoints and selected stations |

Both POST endpoints require JSON with `start` and `finish`. Each may be a
US city and state, such as `"Chicago, IL"`, or a coordinate object. For example,
the short-trip request uses two coordinate objects.

```json
{
  "start": {"latitude": 41.87811, "longitude": -87.6298},
  "finish": {"latitude": 43.0389, "longitude": -87.90647}
}
```

Street addresses are unsupported. The API checks the countries of the first
and last road segments. A route can cross a border in between. The GeoJSON
LineString uses `[longitude, latitude]` order. Duration is in seconds.

### Example response

Selected fields from a Chicago-to-Dallas plan are shown below. The full
response also contains `map_url`, `route_geojson_url`, geometry and each
station's address, unit price, purchase volume and fuel levels.

```json
{
  "start": "Chicago, IL",
  "finish": "Dallas, TX",
  "summary": {
    "distance_miles": 968.167,
    "total_fuel_stops": 3,
    "total_money_spent": "138.63",
    "estimated_trip_fuel_cost": "318.58",
    "currency": "USD"
  },
  "vehicle": {"range_miles": 500, "mpg": 10, "starting_gallons": 50.0},
  "fuel_stops": [
    {"city": "Effingham", "state": "IL", "cost": "62.68"},
    {"city": "Little Rock", "state": "AR", "cost": "26.71"},
    {"city": "Texarkana", "state": "TX", "cost": "49.24"}
  ]
}
```

- **Spent at stops** (`total_money_spent`) adds individual receipts rounded
  to cents. The vehicle starts with 50 gallons, so trips up to 500 miles
  cost $0.00 out of pocket.
- **Estimated trip cost** (`estimated_trip_fuel_cost`) includes the starting
  fuel consumed. The planner values it at the nearest matched station's
  price. The estimate is `null` if there are no matched stations. Currency
  amounts are USD decimal strings.

### Errors

For example, sending only `{"start":"Chicago, IL"}` returns HTTP 400
with `{"finish":["This field is required."]}`.

| HTTP status | Meaning |
| --- | --- |
| 400 | Missing, invalid or equivalent endpoints |
| 404 | Missing or expired map or GeoJSON link. Send the plan request again. |
| 422 | Unknown city, non-US road endpoint or no driving route. The code `insufficient_station_coverage` specifically indicates a gap in reachable stops. |
| 502 | Provider failure or invalid provider response |
| 503 | Routing key missing, provider access denied or quota exhausted |
| 504 | Provider timeout |

## How it works

1. [Validate the request](apps/routes/serializers.py) and [resolve locations](apps/routes/services/routing.py).
   Coordinates and [60 indexed cities](data/cities.csv) need one
   [openrouteservice](https://giscience.github.io/openrouteservice/api-reference/endpoints/directions/)
   directions call on a cache miss. Other cities add one Photon lookup each,
   for at most three calls. The city coordinates come from
   [Plotly's US cities dataset](https://github.com/plotly/datasets/blob/master/us-cities-top-1k.csv).
2. [Find stations](apps/routes/services/station_finder.py) with one query
   for the route's bounding box. A grid limits comparisons to nearby
   road segments. Project each station onto its closest segment, keep
   candidates within two miles and scale their positions to the provider's
   road mileage. Short plans skip this search.
3. [Optimize purchases](apps/routes/services/fuel_optimizer.py) along the
   fixed route using dynamic programming. Between two purchases, fuel can
   shift to the cheaper station until the first departure is full or the
   next arrival is empty. The planner compares these possibilities, including
   skipping stations. It minimizes unrounded spend and breaks ties with
   fewer stops. The [optimizer tests](apps/routes/test_fuel_optimizer.py)
   compare the result against exhaustive search on 300 small trips.
4. [Calculate receipts](apps/routes/services/planning.py) and [save the plan](apps/routes/maps.py).
   The map and download reuse the same snapshot without repeating routing
   or geocoding. The page draws an overview from the embedded route while
   [Leaflet](https://leafletjs.com/) loads from Django's static files.
   The interactive route and stop markers work independently of the
   [OpenStreetMap tiles](https://operations.osmfoundation.org/policies/tiles/).
   If the streets fail to load, use **Retry** or reconnect to the network.
   Neither action requests another route.

**Model limits.** Only matched stations can be selected. The 500-mile range
assumes 10 mpg and no safety reserve. For each selected station, the planner
adds twice the perpendicular offset to estimate driving to the pump and back.
The map line and drive time show the original route. Actual access roads
and barriers can change the distance, cost and feasibility of a stop.

**Caching.** Successful city lookups last up to 24 hours. Routes and map
links last up to one hour. Each new plan reads current prices from SQLite.
A restart or eviction can expire links sooner. Multiple workers need a shared
cache. If the local map appears unstyled, check `DJANGO_DEBUG=true` in
`.env`, restart the server and generate a fresh link. In production, keep
debug off and serve collected static files through the web server.

## Tests and performance

Run the automated tests offline after setting `DJANGO_SECRET_KEY`.
They use a temporary database and simulated provider responses.

```sh
uv run python manage.py test
```

After importing and matching stations, run the live benchmark with a
routing key. The development server can be stopped.

```sh
uv run python -m scripts.benchmark "Chicago, IL" "Dallas, TX"
```

| Chicago to Dallas, one local run | Time | Provider calls |
| --- | ---: | ---: |
| First plan | 1,414 ms | 1 |
| Cached plans (median of 10) | 17 ms | 0 across all 10 |

The [benchmark](scripts/benchmark.py) measures Django request handling,
database queries, optimization and JSON rendering. The first request includes
provider latency. The command blocks provider calls during repeats.
Timings exclude the client-to-server connection and browser rendering.
Network conditions, route length and extra city lookups affect results.
