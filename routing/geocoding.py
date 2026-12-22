"""Turn a start or finish string into a place in the USA.

Every input is resolved offline, with no network call:
- "City, ST", "City ST" or "City, State name", looked up in `data/places.csv.gz`
- "City" alone, if it is a big US city and clearly the main place with that name
- "lat,lon", checked against the state outlines in `data/us_states.geojson`
"""

import csv
import functools
import gzip
import json
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import shapely
from django.conf import settings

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
# "City" alone is accepted only for a big city that is this many times bigger than the next
# place with the same name. Otherwise "Toronto" would quietly mean Toronto, OH.
MIN_BARE_NAME_POPULATION = 250_000
DOMINANT_POPULATION_RATIO = 5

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
# A country at the end of the text: "Dallas, TX, USA", "Chicago, Illinois, United States".
COUNTRY_PATTERN = re.compile(
    r"[\s,]+(?:usa?|u\.s\.(?:a\.?)?|united states(?: of america)?)$", re.IGNORECASE
)
MAX_STATE_NAME_WORDS = 3  # "District of Columbia"
COORDINATES_PATTERN = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")
ABBREVIATIONS = {"st": "saint", "ste": "sainte", "ft": "fort", "mt": "mount"}
# Expanded only as the first word: "N Platte", but not "Avenue N".
DIRECTIONS = {"n": "north", "s": "south", "e": "east", "w": "west"}


@dataclass(frozen=True, slots=True)
class _PlaceRecord:
    place: Place
    population: int


def normalize_place_name(name: str) -> str:
    """Return a lookup key for a place name: "St. Louis " -> "saint louis"."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    words = re.sub(r"[^a-z0-9]+", " ", re.sub(r"[.'’]", "", ascii_name.lower())).split()
    if words:
        words[0] = DIRECTIONS.get(words[0], words[0])
    return " ".join(ABBREVIATIONS.get(word, word) for word in words)


def resolve_place(query: str) -> Place:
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
        return _place_from_coordinates(text, float(match[1]), float(match[2]))

    name = COUNTRY_PATTERN.sub("", text)
    city, _, state_text = name.rpartition(",")
    if city:
        state = _parse_state(state_text)
        if state is not None:
            return _resolve_city_in_state(text, city, state)
        if state_text.strip().upper() in CANADIAN_PROVINCES:
            raise OutsideCoverageError(
                f"'{text}' is not in the USA. Start and finish must be in the USA."
            )
    elif record := _find_city_with_state_at_end(name):
        _check_coverage(text, record.place.state)
        return record.place
    elif records := _place_index().by_name.get(normalize_place_name(name)):
        return _pick_dominant_place(text, records)

    raise PlaceNotFoundError(_not_found_message(text))


def _resolve_city_in_state(text: str, city: str, state: str) -> Place:
    _check_coverage(text, state)
    record = _find_city(city, state)
    if record is None:
        raise PlaceNotFoundError(_not_found_message(text))
    return record.place


def _find_city_with_state_at_end(name: str) -> _PlaceRecord | None:
    """Read "Dallas TX" or "Princeton West Virginia": a city, then its state, with no comma.

    The city must exist in that state, so "Port Washington" is still a city name.
    """
    words = name.split()
    for state_words in range(min(MAX_STATE_NAME_WORDS, len(words) - 1), 0, -1):
        state = _parse_state(" ".join(words[-state_words:]))
        if state and (record := _find_city(" ".join(words[:-state_words]), state)):
            return record
    return None


def _find_city(city: str, state: str) -> _PlaceRecord | None:
    """Look up a city by its name, then by its name without spaces ("LaCrosse", "De Soto")."""
    index = _place_index()
    name = normalize_place_name(city)
    return index.by_name_and_state.get((name, state)) or index.by_squashed_name_and_state.get(
        (name.replace(" ", ""), state)
    )


def _pick_dominant_place(text: str, records: list[_PlaceRecord]) -> Place:
    """Pick the big city a bare name almost surely means, or ask the caller to add a state."""
    biggest = records[0]
    next_population = records[1].population if len(records) > 1 else 0
    if (
        biggest.population >= MIN_BARE_NAME_POPULATION
        and biggest.population >= DOMINANT_POPULATION_RATIO * next_population
    ):
        _check_coverage(text, biggest.place.state)
        return biggest.place
    candidates = [record.place.label for record in records[:5]]
    raise AmbiguousPlaceError(
        f"We cannot be sure which place '{text}' means. "
        f"Add a state, for example '{candidates[0]}'.",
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


def _check_coverage(text: str, state: str) -> None:
    if state in NON_CONTIGUOUS_STATES:
        raise OutsideCoverageError(
            f"'{text}' is in {STATE_NAMES[state]}. "
            "Fuel prices cover only the 48 contiguous states.",
        )


def _parse_state(text: str) -> str | None:
    """Return the two-letter code for "IL", "il", "D.C." or "Illinois", or None."""
    code = text.replace(".", "").replace(" ", "").upper()
    if code in STATE_NAMES:
        return code
    return _state_codes_by_name().get(normalize_place_name(text))


def _not_found_message(text: str) -> str:
    return (
        f"Could not find '{text}' in the USA. "
        "Try 'City, ST', for example 'Dallas, TX', or 'lat,lon'."
    )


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
    by_squashed_name_and_state: dict[tuple[str, str], _PlaceRecord]  # names without spaces
    by_name: dict[str, list[_PlaceRecord]]  # biggest population first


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
    for records in by_name.values():
        records.sort(key=lambda record: record.population, reverse=True)
    by_squashed_name_and_state: dict[tuple[str, str], _PlaceRecord] = {}
    # Small places first, so the biggest place with the same letters wins.
    for (name, state), record in sorted(
        by_name_and_state.items(), key=lambda item: item[1].population
    ):
        by_squashed_name_and_state[(name.replace(" ", ""), state)] = record
    return _PlaceIndex(by_name_and_state, by_squashed_name_and_state, dict(by_name))


@functools.cache
def _state_shapes() -> tuple[shapely.STRtree, list[str]]:
    features = json.loads((DATA_DIR / "us_states.geojson").read_text())["features"]
    shapes = [shapely.geometry.shape(feature["geometry"]) for feature in features]
    return shapely.STRtree(shapes), [feature["properties"]["state"] for feature in features]


@functools.cache
def _state_codes_by_name() -> dict[str, str]:
    return {normalize_place_name(name): code for code, name in STATE_NAMES.items()}
