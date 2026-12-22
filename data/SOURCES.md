# Data sources

| File | Built from | Licence |
|---|---|---|
| `fuel-prices.csv` | The price file attached to the assessment (unchanged) | Provided by Spotter |
| `stations.csv` | `fuel-prices.csv`, placed at town centres by `manage.py build_station_geodata` | — |
| `places.csv.gz` | [GeoNames](https://www.geonames.org/) US populated places, plus the [US Census Gazetteer](https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html) list of towns, 2024 (public domain) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `us_states.geojson` | [US Census cartographic boundary files](https://www.census.gov/geographies/mapping-files/time-series/geo/carto-boundary-file.html), states 1:5m, 2024 | Public domain |

How stations are placed: the price file has no coordinates, so each station gets its town centre. When a state has several places with the same name, the real town in the US Census list is used. Where the lists cannot settle the name or pick the wrong place (27 towns and 1 station), the position is set by hand in `build_station_geodata.py`: the same-name place that best fits the highway in the station's own address.

At request time the API also uses [OSRM](https://project-osrm.org/) for routing (OpenStreetMap data, © OpenStreetMap contributors, [ODbL](https://opendatacommons.org/licenses/odbl/)). It makes no other outside call. Nominatim was used once, by the build script, for 11 stations in towns that are in neither list.

Map tiles on the `/map` page and in the Postman Visualizer come from Esri's World Street Map (free, no key).
