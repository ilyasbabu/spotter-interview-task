.bail on
-- Run from the project root. Only public place data is fetched.
INSTALL httpfs;
LOAD httpfs;
INSTALL spatial;
LOAD spatial;
SET s3_region = 'us-west-2';

-- Overture normalized regions to ISO 3166-2 in November 2026. Some sources
-- still use two-letter abbreviations. Keep both, e.g. US-TX and TX.
CREATE TEMP TABLE fuel_places AS
    SELECT
        names.primary AS name,
        addresses[1].locality AS city,
        regexp_replace(upper(trim(addresses[1].region)), '^US-', '') AS state,
        ST_Y(geometry) AS latitude,
        ST_X(geometry) AS longitude,
        'overture:2026-12-16.0:' || id AS source
    FROM read_parquet(
        's3://overturemaps-us-west-2/release/2026-12-16.0/theme=places/type=place/*',
        hive_partitioning = true
    )
    WHERE bbox.xmin BETWEEN -125 AND -66
      AND bbox.ymin BETWEEN 24 AND 50
      AND addresses[1].country = 'US'
      AND regexp_full_match(upper(trim(addresses[1].region)), '(US-)?[A-Z]{2}')
      AND length(trim(addresses[1].locality)) > 0
      AND length(trim(names.primary)) > 0
      AND (taxonomy.primary IN ('gas_station', 'truck_gas_station', 'truck_stop', 'convenience_store')
           OR basic_category IN ('gas_station', 'truck_gas_station', 'truck_stop', 'convenience_store'))
      AND (operating_status IS NULL OR operating_status = 'open')
      AND confidence >= 0.8;

SELECT count(*) AS places, count(DISTINCT state) AS states FROM fuel_places;
COPY fuel_places TO 'data/overture_places.csv' (FORMAT CSV, HEADER);
