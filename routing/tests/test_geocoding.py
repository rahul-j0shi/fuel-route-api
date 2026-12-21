import httpx
import pytest
import respx
from django.test import override_settings

from routing.exceptions import (
    AmbiguousPlaceError,
    InvalidQueryError,
    OutsideCoverageError,
    PlaceNotFoundError,
)
from routing.geocoding import load_place_data, normalize_place_name, resolve_place, state_at

NOMINATIM_SEARCH = "https://nominatim.openstreetmap.org/search"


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
    resolved = resolve_place(query)

    assert resolved.place.label == "Chicago, IL"
    assert resolved.used_geocoder is False


def test_bare_city_name_resolves_when_one_place_clearly_dominates() -> None:
    assert resolve_place("Chicago").place.state == "IL"


def test_bare_ambiguous_city_name_lists_candidates() -> None:
    with pytest.raises(AmbiguousPlaceError) as error:
        resolve_place("Springfield")

    assert {"Springfield, IL", "Springfield, MO", "Springfield, MA"} <= set(
        error.value.extra["candidates"]
    )


def test_coordinates_resolve_offline_to_their_state() -> None:
    resolved = resolve_place("40.7128,-74.0060")

    assert resolved.place.state == "NY"
    assert resolved.used_geocoder is False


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


@override_settings(NOMINATIM_ENABLED=False)
def test_unknown_place_suggests_close_names() -> None:
    with pytest.raises(PlaceNotFoundError) as error:
        resolve_place("Dalass, TX")

    assert error.value.extra["suggestions"][0] == "Dallas, TX"


@respx.mock
def test_street_address_falls_back_to_nominatim_once_then_uses_the_cache() -> None:
    route = respx.get(NOMINATIM_SEARCH).mock(
        return_value=httpx.Response(
            200,
            json=[{"lat": "38.8977", "lon": "-77.0365", "display_name": "White House, Washington"}],
        )
    )

    first = resolve_place("1600 Pennsylvania Avenue NW, Washington, DC")
    second = resolve_place("1600 Pennsylvania Avenue NW, Washington, DC")

    assert first.used_geocoder is True
    assert first.place.state == second.place.state == "DC"
    assert route.call_count == 1


def test_state_at_returns_none_in_the_ocean() -> None:
    assert state_at(35.0, -60.0) is None


def test_load_place_data_can_run_before_any_lookup() -> None:
    load_place_data()

    assert resolve_place("Dallas, TX").place.state == "TX"
