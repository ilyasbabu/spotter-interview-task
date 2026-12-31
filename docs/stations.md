# Fuel prices and station coverage

Run the commands from the repository root after the [local setup](../README.md#quick-start).
The import and match steps run offline. Only the optional directory refresh
needs network access.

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
The command uses two bundled directories. The [Pilot operator listings](../data/pilot_locations.csv)
provide 108 locations and take priority. A [filtered Overture Places extract](../data/station_places.csv)
adds the remaining 2,507 matches. It includes all 10,205 candidate records
for the assessment's station keys, including competing matches. See the
[source notes and licenses](../data/README.md) and [Foursquare notice](../data/licenses/Foursquare-NOTICE.txt).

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

Overture and the operator directory independently matched 78 of the same
stations. For 76 of those, the points were within 0.1 mile of each other.
That comparison only covers the Pilot network. Some routes can still have
gaps longer than 500 miles between reachable stations.
