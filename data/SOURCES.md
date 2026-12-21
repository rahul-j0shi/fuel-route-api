# Data sources

| File | Built from | Licence |
|---|---|---|
| `fuel-prices.csv` | The price file attached to the assessment (unchanged) | Provided by Spotter |
| `stations.csv` | `fuel-prices.csv`, placed at city centres by `manage.py build_station_geodata` | — |
| `places.csv.gz` | [GeoNames](https://www.geonames.org/) US populated places | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `us_states.geojson` | [US Census cartographic boundary files](https://www.census.gov/geographies/mapping-files/time-series/geo/carto-boundary-file.html), states 1:20m, 2024 | Public domain |

At request time the API also uses [OSRM](https://project-osrm.org/) for routing (OpenStreetMap data, © OpenStreetMap contributors, [ODbL](https://opendatacommons.org/licenses/odbl/)). It uses Nominatim only as a fallback for addresses.

Map tiles on the `/map` page and in the Postman Visualizer come from Esri's World Street Map (free, no key).
