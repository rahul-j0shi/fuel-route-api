"""Where stations are placed. The committed files are checked, and nothing uses the network."""

import csv
from pathlib import Path

import pytest
from django.conf import settings

from stations.management.commands.build_station_geodata import (
    CityLocator,
    GazetteerPlace,
    choose_main_place,
)

DATA_DIR = Path(settings.BASE_DIR) / "data"

HAMLET = GazetteerPlace("Oak Grove", "KY", 37.34421, -86.75471, population=7989)
CITY = GazetteerPlace("Oak Grove", "KY", 36.66505, -87.44279, population=7444)
CENSUS_CITY = GazetteerPlace("Oak Grove", "KY", 36.67377, -87.42251, population=0)


def test_a_real_town_beats_a_bigger_hamlet_with_the_same_name() -> None:
    assert choose_main_place([HAMLET, CITY], [CENSUS_CITY]) == CITY


def test_the_biggest_place_wins_when_the_census_lists_no_such_town() -> None:
    assert choose_main_place([CITY, HAMLET], []) == HAMLET


def test_the_census_position_is_used_when_no_place_is_near_it() -> None:
    assert choose_main_place([HAMLET], [CENSUS_CITY]) == CENSUS_CITY


def test_a_town_that_nothing_settles_is_reported_as_a_guess() -> None:
    twins = [
        GazetteerPlace("Twin", "TN", 35.0, -89.0, population=0),
        GazetteerPlace("Twin", "TN", 36.0, -84.0, population=0),
    ]
    locator = CityLocator([*twins, *REAL_TOWNS_FOR_ALIASES], [])

    locator.locate(1, "Twin", "TN")

    assert locator.guessed == {"Twin, TN"}


REAL_TOWNS_FOR_ALIASES = [
    GazetteerPlace("Alburg", "VT", 44.98, -73.30, 0),
    GazetteerPlace("Hot Springs", "AR", 34.50, -93.06, 0),
    GazetteerPlace("New York City", "NY", 40.71, -74.01, 0),
    GazetteerPlace("Acoma Pueblo", "NM", 34.90, -107.58, 0),
]


@pytest.mark.parametrize(
    ("opis_id", "lat", "lon"),
    [
        # Each one names its road and exit in the price file, and must be next to it.
        (67763, 34.956, -89.516),  # Mount Pleasant, MS: US-72
        (68927, 36.959, -81.931),  # Rosedale, VA: US-19 & SR-80
        (651, 35.871, -88.146),  # Holladay, TN: I-40, exit 126
        (7072, 36.060, -86.672),  # Antioch, TN: I-24, exit 62
        (66293, 34.963, -85.411),  # Wildwood, GA: I-24, exit 169
        (63594, 36.665, -87.443),  # Oak Grove, KY: I-24, exit 89
        (71284, 34.768, -89.449),  # Holly Springs, MS: I-22, exit 30
        (52649, 30.495, -84.454),  # Midway, FL: I-10, exit 192
        (72447, 37.458, -77.296),  # Henrico, VA: I-64, exit 197A
        (52623, 41.890, -72.259),  # Willington, CT: I-84, exit 71
        (64713, 32.735, -86.618),  # Enterprise, AL: I-65, exit 200 ...
        (60114, 31.315, -85.855),  # ... and the city of Enterprise, AL: US-84
    ],
)
def test_stations_are_in_the_town_next_to_their_highway(
    opis_id: int, lat: float, lon: float
) -> None:
    with (DATA_DIR / "stations.csv").open() as file:
        station = next(row for row in csv.DictReader(file) if row["opis_id"] == str(opis_id))

    assert (float(station["lat"]), float(station["lon"])) == pytest.approx((lat, lon), abs=0.01)
