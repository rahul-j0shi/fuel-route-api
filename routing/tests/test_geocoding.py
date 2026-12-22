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


def test_bare_city_name_resolves_when_one_place_clearly_dominates() -> None:
    assert resolve_place("Chicago").state == "IL"


def test_bare_ambiguous_city_name_lists_candidates() -> None:
    with pytest.raises(AmbiguousPlaceError) as error:
        resolve_place("Springfield")

    assert {"Springfield, IL", "Springfield, MO", "Springfield, MA"} <= set(
        error.value.extra["candidates"]
    )


def test_coordinates_resolve_offline_to_their_state() -> None:
    assert resolve_place("40.7128,-74.0060").state == "NY"


@pytest.mark.parametrize("query", ["Toronto, ON", "43.6532,-79.3832", "32.5149,-117.0382"])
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
    ("query", "us_place"), [("Toronto", "Toronto, OH"), ("London", "London, KY")]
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
