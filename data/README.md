# Station directory sources

[station_places.csv](station_places.csv) is a filtered extract of
[Overture Maps Foundation Places](https://docs.overturemaps.org/guides/places/),
release 2026-12-16.0. The project selected US fuel and convenience locations,
normalized state abbreviations, selected six columns, and retained every place
with a name or store key relevant to the supplied station list. Multiple
candidates for a key are intentional. Dropping them can make an ambiguous
match look unique. No assessment prices or OPIS IDs are included.

See [Overture's source list](https://docs.overturemaps.org/attribution/#places)
for contributor and license details.

- Meta, Microsoft, PinMeTo, Krick, RenderSEO, DAC, BrightQuery, Birdeye,
  Uberall and OpenTravel Alliance provide data under
  [CDLA Permissive 2.0](licenses/CDLA-Permissive-2.0.txt).
- Foursquare data was transformed to the Overture schema. Copyright 2024
  Foursquare Labs, Inc. All rights reserved. See the
  [Foursquare notice](licenses/Foursquare-NOTICE.txt), its
  [original source](https://opensource.foursquare.com/places-notice-txt/)
  and the [Apache 2.0 license](licenses/Apache-2.0.txt).
- AllThePlaces data is available under
  [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/).

[pilot_locations.csv](pilot_locations.csv) is a separate operator directory.
Each row lists its source URL. The matcher gives these records priority.
