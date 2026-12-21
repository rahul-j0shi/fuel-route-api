"""Turn a start or finish string into a place in the USA.

Common inputs are resolved offline, with no network call:
- "City, ST" or "City, State name", looked up in `data/places.csv.gz`
- "City" alone, if one place clearly has that name
- "lat,lon", checked against the state outlines in `data/us_states.geojson`

Anything else (for example a street address) falls back to Nominatim, if it is enabled.
"""

import csv
import difflib
import functools
import gzip
import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import shapely
from django.conf import settings
from django.core.cache import cache

from routing.clients import nominatim
from routing.constants import NON_CONTIGUOUS_STATES
from routing.engine.types import Place
from routing.exceptions import (
    AmbiguousPlaceError,
    InvalidQueryError,
    OutsideCoverageError,
    PlaceNotFoundError,
)

DATA_DIR = Path(settings.BASE_DIR) / "data"
MAX_QUERY_LENGTH = 200
# "City" alone is accepted when the biggest match is this many times bigger than the next one.
DOMINANT_POPULATION_RATIO = 5
GEOCODE_CACHE_TTL_S = 30 * 24 * 60 * 60

STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
    "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia",
    "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}  # fmt: skip
CANADIAN_PROVINCES = {"AB", "BC", "MB", "NB", "NL", "NS", "NT", "NU", "ON", "PE", "QC", "SK", "YT"}
COORDINATES_PATTERN = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")
PREFIX_EXPANSIONS = {
    "st": "saint", "ste": "sainte", "ft": "fort", "mt": "mount",
    "n": "north", "s": "south", "e": "east", "w": "west",
}  # fmt: skip


@dataclass(frozen=True, slots=True)
class ResolvedPlace:
    place: Place
    used_geocoder: bool


@dataclass(frozen=True, slots=True)
class _PlaceRecord:
    place: Place
    population: int


def normalize_place_name(name: str) -> str:
    """Return a lookup key for a place name: "St. Louis " -> "saint louis"."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    words = re.sub(r"[^a-z0-9]+", " ", re.sub(r"[.'’]", "", ascii_name.lower())).split()
    if words and words[0] in PREFIX_EXPANSIONS:
        words[0] = PREFIX_EXPANSIONS[words[0]]
    return " ".join(words)


def resolve_place(query: str) -> ResolvedPlace:
    """Resolve one start/finish string to a place in the 48 contiguous states.

    Raises:
        InvalidQueryError: The string is empty or too long.
        AmbiguousPlaceError: A bare city name matches several places.
        OutsideCoverageError: The place is outside the USA, or in Alaska or Hawaii.
        PlaceNotFoundError: Nothing matches.
    """
    text = " ".join(query.split())
    if not text:
        raise InvalidQueryError("The place is empty.")
    if len(text) > MAX_QUERY_LENGTH:
        raise InvalidQueryError(f"The place is longer than {MAX_QUERY_LENGTH} characters.")

    if match := COORDINATES_PATTERN.match(text):
        return ResolvedPlace(_place_from_coordinates(text, float(match[1]), float(match[2])), False)

    city, _, state_text = text.rpartition(",")
    if city:
        state = _parse_state(state_text)
        if state is not None:
            return _resolve_city_in_state(text, city, state)
        if state_text.strip().upper() in CANADIAN_PROVINCES:
            raise OutsideCoverageError(
                f"'{text}' is not in the USA. Start and finish must be in the USA."
            )
    elif records := _place_index().by_name.get(normalize_place_name(text)):
        return ResolvedPlace(_pick_dominant_place(text, records), False)

    return _geocode(text)


def _resolve_city_in_state(text: str, city: str, state: str) -> ResolvedPlace:
    _check_coverage(text, state)
    record = _place_index().by_name_and_state.get((normalize_place_name(city), state))
    if record is not None:
        return ResolvedPlace(record.place, False)
    return _geocode(text)


def _pick_dominant_place(text: str, records: list[_PlaceRecord]) -> Place:
    """Pick the place a bare name almost surely means, or ask the caller to add a state."""
    if len(records) == 1 or records[0].population >= DOMINANT_POPULATION_RATIO * max(
        records[1].population, 1
    ):
        _check_coverage(text, records[0].place.state)
        return records[0].place
    candidates = [record.place.label for record in records[:5]]
    raise AmbiguousPlaceError(
        f"'{text}' matches several places. Add a state, for example '{candidates[0]}'.",
        candidates=candidates,
    )


def _place_from_coordinates(text: str, lat: float, lon: float) -> Place:
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise InvalidQueryError(f"'{text}' is not a valid 'lat,lon' pair.")
    state = state_at(lat, lon)
    if state is None:
        raise OutsideCoverageError(
            f"'{text}' is not in the USA. Start and finish must be in the USA."
        )
    _check_coverage(text, state)
    return Place(name=f"{lat:.5f},{lon:.5f}", state=state, lat=lat, lon=lon)


def _geocode(text: str) -> ResolvedPlace:
    """Look the place up with Nominatim. Only used when the offline lookup misses.

    Answers are cached, so `used_geocoder` is true only when Nominatim was really called.
    """
    if not settings.NOMINATIM_ENABLED:
        raise PlaceNotFoundError(_not_found_message(text), suggestions=_suggestions(text))

    cache_key = "geocode:v1:" + hashlib.sha256(normalize_place_name(text).encode()).hexdigest()
    found = cache.get(cache_key)
    called = found is None
    if called:
        found = nominatim.geocode_address(text) or ()
        cache.set(cache_key, found, GEOCODE_CACHE_TTL_S)
    if not found:
        raise PlaceNotFoundError(_not_found_message(text), suggestions=_suggestions(text))

    lat, lon, display_name = found
    state = state_at(lat, lon)
    if state is None:
        raise OutsideCoverageError(
            f"'{text}' is not in the USA. Start and finish must be in the USA."
        )
    _check_coverage(text, state)
    return ResolvedPlace(Place(display_name.split(",")[0], state, lat, lon), used_geocoder=called)


def _check_coverage(text: str, state: str) -> None:
    if state in NON_CONTIGUOUS_STATES:
        raise OutsideCoverageError(
            f"'{text}' is in {STATE_NAMES[state]}. "
            "Fuel prices cover only the 48 contiguous states.",
        )


def _parse_state(text: str) -> str | None:
    """Return the two-letter code for "IL", "il" or "Illinois", or None."""
    cleaned = text.strip()
    if cleaned.upper() in STATE_NAMES:
        return cleaned.upper()
    return _state_codes_by_name().get(normalize_place_name(cleaned))


def _not_found_message(text: str) -> str:
    return f"Could not find '{text}'. Try 'City, ST', for example 'Dallas, TX', or 'lat,lon'."


def _suggestions(text: str) -> list[str]:
    """Return up to 3 close place names. Searches only the given state when there is one."""
    city_text, _, state_text = text.rpartition(",")
    state = _parse_state(state_text) if city_text else None
    city = normalize_place_name(city_text or text)
    index = _place_index()
    if state is not None:
        names = difflib.get_close_matches(
            city, index.names_by_state.get(state, []), n=3, cutoff=0.8
        )
        return [index.by_name_and_state[(name, state)].place.label for name in names]
    names = difflib.get_close_matches(city, index.by_name.keys(), n=3, cutoff=0.8)
    return [index.by_name[name][0].place.label for name in names]


def load_place_data() -> None:
    """Read the place list and state outlines now, instead of on the first request."""
    _place_index()
    _state_shapes()


def state_at(lat: float, lon: float) -> str | None:
    """Return the state that contains the point, or None if it is outside the USA."""
    tree, states = _state_shapes()
    hits = tree.query(shapely.Point(lon, lat), predicate="intersects")
    return states[int(hits[0])] if len(hits) else None


@dataclass(frozen=True, slots=True)
class _PlaceIndex:
    by_name_and_state: dict[tuple[str, str], _PlaceRecord]
    by_name: dict[str, list[_PlaceRecord]]  # biggest population first
    names_by_state: dict[str, list[str]]  # for fast "did you mean" within one state


@functools.cache
def _place_index() -> _PlaceIndex:
    by_name_and_state: dict[tuple[str, str], _PlaceRecord] = {}
    by_name: dict[str, list[_PlaceRecord]] = defaultdict(list)
    with gzip.open(DATA_DIR / "places.csv.gz", "rt", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            place = Place(row["name"], row["state"], float(row["lat"]), float(row["lon"]))
            record = _PlaceRecord(place, int(row["population"]))
            name = normalize_place_name(row["name"])
            by_name_and_state[(name, row["state"])] = record
            by_name[name].append(record)
    names_by_state: dict[str, list[str]] = defaultdict(list)
    for name, state in by_name_and_state:
        names_by_state[state].append(name)
    for records in by_name.values():
        records.sort(key=lambda record: record.population, reverse=True)
    return _PlaceIndex(by_name_and_state, dict(by_name), dict(names_by_state))


@functools.cache
def _state_shapes() -> tuple[shapely.STRtree, list[str]]:
    features = json.loads((DATA_DIR / "us_states.geojson").read_text())["features"]
    shapes = [shapely.geometry.shape(feature["geometry"]) for feature in features]
    return shapely.STRtree(shapes), [feature["properties"]["state"] for feature in features]


@functools.cache
def _state_codes_by_name() -> dict[str, str]:
    return {normalize_place_name(name): code for code, name in STATE_NAMES.items()}
