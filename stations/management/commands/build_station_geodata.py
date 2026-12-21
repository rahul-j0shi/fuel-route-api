"""Build the committed data files from the raw price CSV. Run once, offline.

Reads `data/fuel-prices.csv` and public gazetteers, and writes:
- `data/stations.csv`: one row per US station, with a mean price and coordinates
- `data/places.csv.gz`: US places used to resolve "City, ST" inputs without a network call
- `data/us_states.geojson`: state outlines used to check that a "lat,lon" input is in the USA

This command uses the network (downloads into `.cache/`, plus a few Nominatim lookups).
The API never runs it. Reviewers only need `load_stations`.
"""

import csv
import difflib
import gzip
import json
import time
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path
from typing import Any

import httpx
from django.conf import settings
from django.core.management.base import BaseCommand

from routing.geocoding import normalize_place_name

DATA_DIR = Path(settings.BASE_DIR) / "data"
CACHE_DIR = Path(settings.BASE_DIR) / ".cache"
GEONAMES_US_URL = "https://download.geonames.org/export/dump/US.zip"
STATE_SHAPES_URL = "https://www2.census.gov/geo/tiger/GENZ2024/shp/cb_2024_us_state_20m.zip"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "fuel-route-api/1.0 (assessment build script)"

CANADIAN_PROVINCES = {"AB", "BC", "MB", "NB", "NL", "NS", "NT", "NU", "ON", "PE", "QC", "SK", "YT"}
US_STATES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI", "ID", "IL", "IN",
    "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH",
    "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT",
    "VT", "VA", "WA", "WV", "WI", "WY",
}  # fmt: skip
FUZZY_MATCH_CUTOFF = 0.9
# Big cities also get their common alternate names ("New York" for "New York City").
ALTERNATE_NAME_MIN_POPULATION = 50_000
# Price-file towns the gazetteer knows under another name (checked by hand).
CITY_ALIASES = {
    ("Hot Springs National Park", "AR"): "Hot Springs",
    ("Pueblo Of Acoma", "NM"): "Acoma Pueblo",
}
# Towns the gazetteer lists only as a township, placed by hand from GeoNames.
MANUAL_CITY_CENTRES = {
    ("Crescent", "PA"): (40.5561, -80.2211),  # Crescent Township, on SR-51
}
PRICE_PLACES = Decimal("0.00001")


@dataclass(frozen=True, slots=True)
class GazetteerPlace:
    name: str
    state: str
    lat: float
    lon: float
    population: int
    alternate_names: tuple[str, ...] = ()


class Command(BaseCommand):
    help = "Build data/stations.csv, data/places.csv.gz and data/us_states.geojson (uses network)."

    def handle(self, *args: Any, **options: Any) -> None:
        CACHE_DIR.mkdir(exist_ok=True)
        places = read_geonames_places(download(GEONAMES_US_URL, "US.zip"))
        stations, report = build_stations(DATA_DIR / "fuel-prices.csv", places)

        write_stations(DATA_DIR / "stations.csv", stations)
        write_places(DATA_DIR / "places.csv.gz", places, stations)
        write_state_shapes(DATA_DIR / "us_states.geojson", download(STATE_SHAPES_URL, "states.zip"))

        for line in report:
            self.stdout.write(line)
        self.stdout.write(self.style.SUCCESS("Done. Commit the files in data/."))


def download(url: str, file_name: str) -> Path:
    """Download a file into `.cache/` once and reuse it on later runs."""
    path = CACHE_DIR / file_name
    if not path.exists():
        with httpx.stream("GET", url, headers={"User-Agent": USER_AGENT}, timeout=120) as response:
            response.raise_for_status()
            with path.open("wb") as file:
                for chunk in response.iter_bytes():
                    file.write(chunk)
    return path


def read_geonames_places(zip_path: Path) -> list[GazetteerPlace]:
    """Return every US populated place (GeoNames feature class "P")."""
    places = []
    with zipfile.ZipFile(zip_path) as archive, archive.open("US.txt") as raw:
        for line in raw:
            columns = line.decode("utf-8").rstrip("\n").split("\t")
            if columns[6] != "P" or columns[10] not in US_STATES:
                continue
            population = int(columns[14] or 0)
            alternates = ()
            if population >= ALTERNATE_NAME_MIN_POPULATION:
                alternates = tuple(
                    name
                    for name in columns[3].split(",")
                    if len(name) >= 3
                    and name.replace(" ", "").replace("-", "").isascii()
                    and name.replace(" ", "").replace("-", "").isalpha()
                )
            places.append(
                GazetteerPlace(
                    name=columns[1],
                    state=columns[10],
                    lat=float(columns[4]),
                    lon=float(columns[5]),
                    population=population,
                    alternate_names=alternates,
                )
            )
    return places


def build_stations(
    csv_path: Path, places: list[GazetteerPlace]
) -> tuple[list[dict[str, Any]], list[str]]:
    """Clean the price file and give every US station coordinates.

    Rules: trim whitespace, drop Canadian rows, merge rows that share an OPIS ID (mean price,
    most common name), then place each station at its city centre.
    """
    with csv_path.open(encoding="utf-8") as file:
        rows = [
            {key: " ".join(value.split()) for key, value in row.items()}
            for row in csv.DictReader(file)
        ]

    us_rows = [row for row in rows if row["State"] not in CANADIAN_PROVINCES]
    rows_by_id: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in us_rows:
        rows_by_id[row["OPIS Truckstop ID"]].append(row)

    locator = CityLocator(places)
    stations = []
    for opis_id, station_rows in rows_by_id.items():
        first = station_rows[0]
        prices = [Decimal(row["Retail Price"]) for row in station_rows]
        location = locator.locate(first["City"], first["State"])
        if location is None:
            continue
        lat, lon, precision = location
        stations.append(
            {
                "opis_id": int(opis_id),
                "name": Counter(row["Truckstop Name"] for row in station_rows).most_common(1)[0][0],
                "address": first["Address"],
                "city": first["City"],
                "state": first["State"],
                "rack_id": int(first["Rack ID"]),
                "price_per_gallon_usd": (sum(prices) / len(prices)).quantize(
                    PRICE_PLACES, rounding=ROUND_HALF_EVEN
                ),
                "price_observations": len(prices),
                "lat": round(lat, 5),
                "lon": round(lon, 5),
                "location_precision": precision,
            }
        )
    stations.sort(key=lambda station: station["opis_id"])

    precision_counts = Counter(station["location_precision"] for station in stations)
    repeated_ids = [rows for rows in rows_by_id.values() if len(rows) > 1]
    repeated_with_new_price = sum(
        1 for r in repeated_ids if len({x["Retail Price"] for x in r}) > 1
    )
    report = [
        f"Rows in price file ............ {len(rows)}",
        f"Canadian rows dropped ......... {len(rows) - len(us_rows)}",
        f"US stations (unique OPIS ID) .. {len(rows_by_id)}",
        f"IDs listed more than once ..... {len(repeated_ids)} "
        f"({repeated_with_new_price} with different prices; mean used)",
        f"Placed at city centre ......... {precision_counts['city']}",
        f"Placed by close name match .... {precision_counts['city_fuzzy']}",
        f"Placed by geocoder ............ {precision_counts['geocoder']}",
        f"Not placed (left out) ......... {len(rows_by_id) - len(stations)}: {locator.unplaced}",
    ]
    return stations, report


class CityLocator:
    """Find a city centre for a (city, state) pair, trying the most exact method first."""

    def __init__(self, places: list[GazetteerPlace]) -> None:
        self.by_name: dict[tuple[str, str], GazetteerPlace] = {}
        self.by_squashed_name: dict[tuple[str, str], GazetteerPlace] = {}
        self.names_by_state: dict[str, list[str]] = defaultdict(list)
        # Visit small places first so a bigger place with the same name wins.
        for place in sorted(places, key=lambda p: p.population):
            name = normalize_place_name(place.name)
            self.by_name[(name, place.state)] = place
            self.by_squashed_name[(name.replace(" ", ""), place.state)] = place
        for name, state in self.by_name:
            self.names_by_state[state].append(name)
        self.unplaced: list[str] = []

    def locate(self, city: str, state: str) -> tuple[float, float, str] | None:
        if (city, state) in MANUAL_CITY_CENTRES:
            lat, lon = MANUAL_CITY_CENTRES[(city, state)]
            return lat, lon, "city"
        name = normalize_place_name(CITY_ALIASES.get((city, state), city))
        if place := self.by_name.get((name, state)):
            return place.lat, place.lon, "city"
        # "Mc Calla" vs "McCalla", "La Place" vs "LaPlace": the same name with different spacing.
        if place := self.by_squashed_name.get((name.replace(" ", ""), state)):
            return place.lat, place.lon, "city_fuzzy"
        close = difflib.get_close_matches(
            name, self.names_by_state[state], n=1, cutoff=FUZZY_MATCH_CUTOFF
        )
        if close:
            place = self.by_name[(close[0], state)]
            return place.lat, place.lon, "city_fuzzy"
        if found := geocode_city(city, state):
            return found[0], found[1], "geocoder"
        self.unplaced.append(f"{city}, {state}")
        return None


def geocode_city(city: str, state: str) -> tuple[float, float] | None:
    """Ask Nominatim for a city centre. Answers are saved in `.cache/` so reruns skip them.

    Waits 1 second before each call, as Nominatim's usage policy asks, and retries once.
    """
    saved_path = CACHE_DIR / "geocoded_cities.json"
    saved: dict[str, list[float]] = (
        json.loads(saved_path.read_text()) if saved_path.exists() else {}
    )
    key = f"{city}|{state}"
    if key in saved:
        return (saved[key][0], saved[key][1]) if saved[key] else None

    for _attempt in range(2):
        time.sleep(1)
        try:
            response = httpx.get(
                NOMINATIM_URL,
                params={
                    "city": city,
                    "state": state,
                    "countrycodes": "us",
                    "format": "json",
                    "limit": 1,
                },
                headers={"User-Agent": USER_AGENT},
                timeout=20,
            )
            response.raise_for_status()
        except httpx.HTTPError:
            continue
        results = response.json()
        saved[key] = [float(results[0]["lat"]), float(results[0]["lon"])] if results else []
        saved_path.write_text(json.dumps(saved, indent=1))
        return (saved[key][0], saved[key][1]) if saved[key] else None
    return None  # the service is down; the station is reported as not placed


def write_stations(path: Path, stations: list[dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(stations[0]))
        writer.writeheader()
        writer.writerows(stations)


def write_places(path: Path, places: list[GazetteerPlace], stations: list[dict[str, Any]]) -> None:
    """Keep places with a known population, plus every town that has a station."""
    station_towns = {(normalize_place_name(s["city"]), s["state"]) for s in stations}
    best: dict[tuple[str, str], GazetteerPlace] = {}
    for place in places:
        key = (normalize_place_name(place.name), place.state)
        if place.population == 0 and key not in station_towns:
            continue
        if key not in best or place.population > best[key].population:
            best[key] = place
    # Alternate names of big cities, unless a real place already has that name in the state.
    for place in sorted(places, key=lambda p: -p.population):
        for alternate in place.alternate_names:
            key = (normalize_place_name(alternate), place.state)
            if key not in best:
                best[key] = GazetteerPlace(
                    alternate, place.state, place.lat, place.lon, place.population
                )
    # Station towns that matched only by spacing or spelling: add them under the station's spelling.
    for station in stations:
        key = (normalize_place_name(station["city"]), station["state"])
        if key not in best:
            best[key] = GazetteerPlace(
                station["city"], station["state"], station["lat"], station["lon"], 0
            )

    with gzip.open(path, "wt", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["name", "state", "lat", "lon", "population"])
        for place in sorted(best.values(), key=lambda p: (p.state, p.name)):
            writer.writerow(
                [
                    place.name,
                    place.state,
                    round(place.lat, 5),
                    round(place.lon, 5),
                    place.population,
                ]
            )


def write_state_shapes(path: Path, zip_path: Path) -> None:
    """Convert the Census state shapefile to a small GeoJSON file (coordinates to 4 decimals)."""
    import shapefile  # pyshp: needed only for this build step

    with zipfile.ZipFile(zip_path) as archive:
        archive.extractall(CACHE_DIR / "states")
    reader = shapefile.Reader(str(CACHE_DIR / "states" / "cb_2024_us_state_20m"))
    features = []
    for record in reader.shapeRecords():
        state = record.record["STUSPS"]
        if state not in US_STATES:
            continue
        geometry = record.shape.__geo_interface__
        features.append(
            {
                "type": "Feature",
                "properties": {"state": state},
                "geometry": round_coordinates(geometry),
            }
        )
    path.write_text(
        json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":"))
    )


def round_coordinates(geometry: dict[str, Any]) -> dict[str, Any]:
    def round_nested(value: Any) -> Any:
        if isinstance(value, (list, tuple)) and value and isinstance(value[0], float):
            return [round(v, 4) for v in value]
        return [round_nested(v) for v in value]

    return {"type": geometry["type"], "coordinates": round_nested(geometry["coordinates"])}
