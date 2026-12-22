import pytest

from routing.exceptions import (
    AmbiguousPlaceError,
    InvalidQueryError,
    OutsideCoverageError,
    PlaceNotFoundError,
)
from routing.geocoding import load_place_data, normalize_place_name, resolve_place, state_at


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("St. Louis ", "saint louis"),
        ("Ft Worth", "fort worth"),
        ("Mt. Vernon", "mount vernon"),
        ("Port St. Lucie", "port saint lucie"),
        ("N Las Vegas", "north las vegas"),
        ("Avenue N", "avenue n"),
        ("O'Fallon", "ofallon"),
        ("Española", "espanola"),
        ("  New   York ", "new york"),
    ],
)
def test_normalize_place_name(raw: str, expected: str) -> None:
    assert normalize_place_name(raw) == expected


@pytest.mark.parametrize("query", ["Chicago, IL", "chicago,il", "  Chicago ,  Illinois "])
def test_city_and_state_resolve_offline_in_any_spelling(query: str) -> None:
    assert resolve_place(query).label == "Chicago, IL"


@pytest.mark.parametrize(
    ("query", "label"),
    [
        ("Washington, D.C.", "Washington, DC"),
        ("New York, NY, USA", "New York, NY"),
        ("Chicago, Illinois, United States", "Chicago, IL"),
        ("Dallas TX", "Dallas, TX"),
        ("Port St. Lucie, FL", "Port Saint Lucie, FL"),
        ("Washington DC", "Washington, DC"),
        ("Dallas, TX, U.S.A.", "Dallas, TX"),
        ("Dallas, USA", "Dallas, TX"),
        ("Princeton West Virginia", "Princeton, WV"),  # not Princeton in Virginia
        ("Kansas City Kansas", "Kansas City, KS"),
        ("new york new york", "New York, NY"),
        ("East St. Louis, IL", "East Saint Louis, IL"),
        ("LaCrosse, WI", "La Crosse, WI"),
        ("De Soto, TX", "DeSoto, TX"),
    ],
)
def test_common_ways_to_type_a_us_place(query: str, label: str) -> None:
    assert resolve_place(query).label == label


def test_a_state_name_inside_a_city_name_is_not_read_as_the_state() -> None:
    # "Port Washington" is a town in several states, not a town called Port in Washington.
    with pytest.raises(AmbiguousPlaceError) as error:
        resolve_place("Port Washington")

    assert "Port Washington, NY" in error.value.extra["candidates"]


@pytest.mark.parametrize(
    ("query", "lat", "lon"),
    [
        ("Morehead, KY", 38.18, -83.43),  # not the hamlet 214 miles west
        ("Geneva, OH", 41.81, -80.95),  # not the hamlet 167 miles south
        ("Fairfield, IL", 38.38, -88.36),  # not the district near Chicago
        ("San Francisco, CA", 37.77, -122.42),  # not the islands inside its city limits
    ],
)
def test_a_town_name_means_the_real_town(query: str, lat: float, lon: float) -> None:
    place = resolve_place(query)

    assert (place.lat, place.lon) == pytest.approx((lat, lon), abs=0.02)


@pytest.mark.parametrize("query", ["Frisco", "Concordia", "Crescent City", "Hudson"])
def test_old_nicknames_of_big_cities_are_not_guessed(query: str) -> None:
    # GeoNames lists "Frisco" as San Francisco, but Frisco, TX is a city of 200,000 people.
    with pytest.raises(AmbiguousPlaceError):
        resolve_place(query)


def test_bare_city_name_resolves_when_one_place_clearly_dominates() -> None:
    assert resolve_place("Chicago").state == "IL"


def test_bare_ambiguous_city_name_lists_candidates() -> None:
    with pytest.raises(AmbiguousPlaceError) as error:
        resolve_place("Springfield")

    assert {"Springfield, IL", "Springfield, MO", "Springfield, MA"} <= set(
        error.value.extra["candidates"]
    )


@pytest.mark.parametrize(
    ("query", "state"),
    [
        ("40.7128,-74.0060", "NY"),
        ("33.0370,-117.2920", "CA"),  # Encinitas, on the coast
        ("24.5551,-81.7800", "FL"),  # Key West
        ("42.3314,-83.0458", "MI"),  # Detroit, across the river from Canada
    ],
)
def test_coordinates_resolve_offline_to_their_state(query: str, state: str) -> None:
    assert resolve_place(query).state == state


@pytest.mark.parametrize(
    "query",
    [
        "Toronto, ON",
        "43.6532,-79.3832",  # Toronto
        "32.5149,-117.0382",  # Tijuana
        "42.3149,-83.0364",  # Windsor, Ontario, across the river from Detroit
        "0,0",
        "-74.0060,40.7128",  # New York with lat and lon swapped
    ],
)
def test_places_outside_the_usa_are_rejected(query: str) -> None:
    with pytest.raises(OutsideCoverageError, match="not in the USA"):
        resolve_place(query)


@pytest.mark.parametrize("query", ["Anchorage, AK", "Honolulu, Hawaii", "21.3069,-157.8583"])
def test_alaska_and_hawaii_are_outside_station_coverage(query: str) -> None:
    with pytest.raises(OutsideCoverageError, match="48 contiguous states"):
        resolve_place(query)


@pytest.mark.parametrize("query", ["", "   ", "x" * 201, "95.0,10.0"])
def test_invalid_input_is_rejected(query: str) -> None:
    with pytest.raises(InvalidQueryError):
        resolve_place(query)


@pytest.mark.parametrize(
    ("query", "us_place"),
    [
        ("Toronto", "Toronto, OH"),
        ("London", "London, KY"),
        ("Vancouver", "Vancouver, WA"),
        ("Athens", "Athens, GA"),
        ("Birmingham", "Birmingham, AL"),
    ],
)
def test_bare_name_that_is_not_a_big_us_city_asks_for_the_state(query: str, us_place: str) -> None:
    # Toronto and London are big cities abroad, but only small towns in the USA. Guessing the
    # small US town would quietly plan the wrong trip.
    with pytest.raises(AmbiguousPlaceError, match="Add a state") as error:
        resolve_place(query)

    assert us_place in error.value.extra["candidates"]


@pytest.mark.parametrize("query", ["Mexico City", "Dalass, TX", "1600 Pennsylvania Ave, DC"])
def test_unknown_place_explains_the_accepted_formats(query: str) -> None:
    with pytest.raises(PlaceNotFoundError, match="in the USA.*City, ST"):
        resolve_place(query)


def test_state_at_returns_none_in_the_ocean() -> None:
    assert state_at(35.0, -60.0) is None


def test_load_place_data_can_run_before_any_lookup() -> None:
    load_place_data()

    assert resolve_place("Dallas, TX").state == "TX"
