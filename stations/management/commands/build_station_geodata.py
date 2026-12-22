"""Build the committed data files from the raw price CSV. Run once, offline.

Reads `data/fuel-prices.csv` (never changed), the GeoNames place list and the US Census lists
of towns and states, and writes:
- `data/stations.csv`: one row per US station, with a mean price and coordinates
- `data/places.csv.gz`: US places used to resolve "City, ST" inputs without a network call
- `data/us_states.geojson`: state outlines used to check that a "lat,lon" input is in the USA

This command uses the network (downloads into `.cache/`, plus a few Nominatim lookups).
The API never runs it. Reviewers only need `load_stations`.
"""

import csv
import gzip
import json
import re
import time
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from django.conf import settings
from django.core.management.base import BaseCommand

from routing.engine.geo import haversine_miles
from routing.geocoding import normalize_place_name

DATA_DIR = Path(settings.BASE_DIR) / "data"
CACHE_DIR = Path(settings.BASE_DIR) / ".cache"
GEONAMES_US_URL = "https://download.geonames.org/export/dump/US.zip"
CENSUS_TOWNS_URL = (
    "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/"
    "2024_Gaz_place_national.zip"
)
# The 1:5,000,000 outlines. The smaller 1:20,000,000 file leaves out coast towns such as
# Encinitas, CA and puts Windsor, Ontario in Michigan.
STATE_SHAPES_NAME = "cb_2024_us_state_5m"
STATE_SHAPES_URL = f"https://www2.census.gov/geo/tiger/GENZ2024/shp/{STATE_SHAPES_NAME}.zip"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "fuel-route-api/1.0 (assessment build script)"

CANADIAN_PROVINCES = {"AB", "BC", "MB", "NB", "NL", "NS", "NT", "NU", "ON", "PE", "QC", "SK", "YT"}
US_STATES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI", "ID", "IL", "IN",
    "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH",
    "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT",
    "VT", "VA", "WA", "WV", "WI", "WY",
}  # fmt: skip
# Census codes for a real borough, city, town or village (not a statistical area).
CENSUS_TOWN_TYPES = {"21", "25", "43", "47"}
# How far a GeoNames place may be from the Census centre of the same town. San Francisco needs
# 34 miles, because its city limits include islands far out at sea.
SAME_TOWN_MILES = 40.0
# Same-name places closer than this are treated as one town.
SAME_SPOT_MILES = 10.0
# (name, state) -> the name GeoNames uses. Checked by hand.
CITY_ALIASES = {
    ("Alburgh", "VT"): "Alburg",
    ("Hot Springs National Park", "AR"): "Hot Springs",
    ("New York", "NY"): "New York City",
    ("NYC", "NY"): "New York City",
    ("Pueblo Of Acoma", "NM"): "Acoma Pueblo",
}
# Towns where the sources cannot settle which same-name place is meant, or pick the wrong one.
# Each position was chosen by hand: the place that best fits the highways in the address of the
# stations there (in the comment). Positions are from GeoNames.
MANUAL_CITY_CENTRES = {
    ("Antioch", "TN"): (36.06006, -86.67222),  # I-24, exit 62
    ("Baker", "FL"): (30.79713, -86.68134),  # SR-4
    ("Cedar Creek", "TX"): (30.08716, -97.50083),  # SR-71
    ("Cedar Grove", "TN"): (35.81701, -88.59561),  # I-40, exit 101 & SR-104
    ("Chesterfield", "VA"): (37.37709, -77.50582),  # SR-10 & SR-145
    ("Cottondale", "AL"): (33.18956, -87.45167),  # I-20/I-59, exit 77
    ("Crescent", "PA"): (40.5561, -80.2211),  # Crescent Township, on SR-51
    ("Denmark", "TN"): (35.53285, -89.00395),  # I-40, exit 68 & SR-138
    ("Evergreen", "NC"): (34.40822, -78.90169),  # SR-242
    ("Fortson", "GA"): (32.60708, -84.93715),  # I-185, exit 19 & SR-315
    ("Henrico", "VA"): (37.45771, -77.29646),  # Henrico County: I-295, exit 22A & I-64, exit 197A
    ("Holladay", "TN"): (35.87062, -88.14587),  # I-40, exit 126 & US-641
    ("Irvington", "AL"): (30.50686, -88.23389),  # I-10, exit 10
    ("Ivydale", "WV"): (38.53565, -81.03483),  # I-79, exit 40 & SR-16
    ("Knoxville", "AL"): (32.99235, -87.79057),  # I-59/I-20, exit 52 & US-43
    ("Liberty", "PA"): (41.55841, -77.10469),  # US-15 & SR-414
    ("Mount Nebo", "WV"): (38.20011, -80.85121),  # US-19 & SR-129
    ("Mount Pleasant", "MS"): (34.95593, -89.51591),  # US-72
    ("Nottingham", "MD"): (39.364, -76.45218),  # SR-7 & SR-43
    ("Pleasant Hill", "NC"): (36.5321, -77.53553),  # I-95, exit 180 & SR-48
    ("Powhatan", "VA"): (37.54209, -77.91889),  # US-60
    ("Prairie Hill", "TX"): (31.65517, -96.78888),  # SR-84 & FM-73
    ("Rosedale", "VA"): (36.95928, -81.93124),  # US-19 & SR-80
    ("Union Grove", "NC"): (36.02458, -80.86618),  # I-77, exit 65 & SR-901
    ("Westover", "MD"): (38.12401, -75.70632),  # US-13
    ("Wildwood", "GA"): (34.96341, -85.41107),  # I-24, exit 169
    ("Willington", "CT"): (41.88955, -72.25934),  # Town of Willington: I-84, exit 71
}
# One station whose address does not fit the main town with its name.
MANUAL_STATION_CENTRES = {
    64713: (32.73485, -86.61804),  # I-65, exit 200: Enterprise in Chilton County, AL
}
PRICE_PLACES = Decimal("0.00001")


@dataclass(frozen=True, slots=True)
class GazetteerPlace:
    name: str
    state: str
    lat: float
    lon: float
    population: int


PlacesByName = dict[tuple[str, str], list[GazetteerPlace]]  # key: (normalized name, state)


class Command(BaseCommand):
    help = "Build data/stations.csv, data/places.csv.gz and data/us_states.geojson (uses network)."

    def handle(self, *args: Any, **options: Any) -> None:
        CACHE_DIR.mkdir(exist_ok=True)
        places = read_geonames_places(download(GEONAMES_US_URL, "US.zip"))
        towns = read_census_towns(download(CENSUS_TOWNS_URL, "census_towns.zip"))
        locator = CityLocator(places, towns)
        stations, report = build_stations(DATA_DIR / "fuel-prices.csv", locator)

        write_stations(DATA_DIR / "stations.csv", stations)
        write_places(DATA_DIR / "places.csv.gz", locator, stations)
        write_state_shapes(
            DATA_DIR / "us_states.geojson", download(STATE_SHAPES_URL, f"{STATE_SHAPES_NAME}.zip")
        )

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
            places.append(
                GazetteerPlace(
                    name=columns[1],
                    state=columns[10],
                    lat=float(columns[4]),
                    lon=float(columns[5]),
                    population=int(columns[14] or 0),
                )
            )
    return places


def read_census_towns(zip_path: Path) -> list[GazetteerPlace]:
    """Return every real US town with its official centre. The file has no population."""
    with zipfile.ZipFile(zip_path) as archive:
        text = archive.read("2024_Gaz_place_national.txt").decode("utf-8")
    header, *lines = [[cell.strip() for cell in line.split("\t")] for line in text.splitlines()]
    towns = []
    for line in lines:
        row = dict(zip(header, line, strict=True))
        if row["LSAD"] in CENSUS_TOWN_TYPES and row["USPS"] in US_STATES:
            name = re.sub(r" (borough|city|town|village)$", "", row["NAME"])
            lat, lon = float(row["INTPTLAT"]), float(row["INTPTLONG"])
            towns.append(GazetteerPlace(name, row["USPS"], lat, lon, population=0))
    return towns


def build_stations(
    csv_path: Path, locator: "CityLocator"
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

    stations = []
    for opis_id, station_rows in rows_by_id.items():
        first = station_rows[0]
        prices = [Decimal(row["Retail Price"]) for row in station_rows]
        location = locator.locate(int(opis_id), first["City"], first["State"])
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
        f"Placed by name without spaces . {precision_counts['city_fuzzy']}",
        f"Placed by geocoder ............ {precision_counts['geocoder']}",
        f"Not placed (left out) ......... {len(rows_by_id) - len(stations)}: {locator.unplaced}",
        f"Towns that are a guess ........ {len(locator.guessed)}: {sorted(locator.guessed)}",
    ]
    return stations, report


def group_by_name(places: list[GazetteerPlace]) -> PlacesByName:
    groups: PlacesByName = defaultdict(list)
    for place in places:
        groups[(normalize_place_name(place.name), place.state)].append(place)
    return groups


def miles_between(a: GazetteerPlace, b: GazetteerPlace) -> float:
    return float(
        haversine_miles(np.array(a.lat), np.array(a.lon), np.array(b.lat), np.array(b.lon))
    )


def choose_main_place(
    same_name: list[GazetteerPlace], towns: list[GazetteerPlace]
) -> GazetteerPlace:
    """Pick the place that a town name means, when a state has several with that name.

    A real town in the Census list beats a hamlet or a city district, whatever population
    GeoNames gives them. After that, the biggest population wins.
    """
    matches = []
    for town in towns:
        nearest = min(same_name, key=lambda place: miles_between(place, town), default=town)
        is_same_town = miles_between(nearest, town) <= SAME_TOWN_MILES
        matches.append(nearest if is_same_town else town)
    return max(matches or same_name, key=lambda place: place.population)


class CityLocator:
    """Find a city centre for a (city, state) pair, trying the most exact method first."""

    def __init__(self, places: list[GazetteerPlace], towns: list[GazetteerPlace]) -> None:
        self.places_by_name = group_by_name(places)
        self.towns_by_name = group_by_name(towns)
        self.main_places = {
            key: choose_main_place(
                self.places_by_name.get(key, []), self.towns_by_name.get(key, [])
            )
            for key in self.places_by_name.keys() | self.towns_by_name.keys()
        }
        for (alias, state), name in CITY_ALIASES.items():
            place = self.main_places[(normalize_place_name(name), state)]
            self.main_places[(normalize_place_name(alias), state)] = replace(place, name=alias)
        self.by_squashed_name: dict[tuple[str, str], GazetteerPlace] = {}
        # Visit small places first so a bigger place with the same name wins.
        for (name, state), place in sorted(
            self.main_places.items(), key=lambda item: (item[1].population, item[0])
        ):
            self.by_squashed_name[(name.replace(" ", ""), state)] = place
        self.unplaced: list[str] = []
        self.guessed: set[str] = set()

    def locate(self, opis_id: int, city: str, state: str) -> tuple[float, float, str] | None:
        manual = MANUAL_STATION_CENTRES.get(opis_id) or MANUAL_CITY_CENTRES.get((city, state))
        if manual:
            return manual[0], manual[1], "city"
        key = (normalize_place_name(city), state)
        if place := self.main_places.get(key):
            if self._is_guess(key, place):
                self.guessed.add(f"{city}, {state}")
            return place.lat, place.lon, "city"
        # "Mc Calla" vs "McCalla", "La Place" vs "LaPlace": the same name with different spacing.
        if place := self.by_squashed_name.get((key[0].replace(" ", ""), state)):
            return place.lat, place.lon, "city_fuzzy"
        if found := geocode_city(city, state):
            return found[0], found[1], "geocoder"
        self.unplaced.append(f"{city}, {state}")
        return None

    def _is_guess(self, key: tuple[str, str], chosen: GazetteerPlace) -> bool:
        """True when nothing in the sources says which of several places is the right one."""
        return key not in self.towns_by_name and any(
            place.population == chosen.population and miles_between(place, chosen) > SAME_SPOT_MILES
            for place in self.places_by_name.get(key, [])
        )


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


def write_places(path: Path, locator: CityLocator, stations: list[dict[str, Any]]) -> None:
    """Keep every real town, every place with a known population and every town with a station.

    A station town with no known population gets the station's position, which may have been
    checked by hand.
    """
    kept = {
        key: place
        for key, place in locator.main_places.items()
        if place.population > 0 or key in locator.towns_by_name
    }
    for station in stations:
        key = (normalize_place_name(station["city"]), station["state"])
        if key not in kept:
            kept[key] = GazetteerPlace(
                station["city"], station["state"], station["lat"], station["lon"], 0
            )

    with gzip.open(path, "wt", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["name", "state", "lat", "lon", "population"])
        for place in sorted(kept.values(), key=lambda p: (p.state, p.name)):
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
        archive.extractall(CACHE_DIR / STATE_SHAPES_NAME)
    reader = shapefile.Reader(str(CACHE_DIR / STATE_SHAPES_NAME / STATE_SHAPES_NAME))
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
