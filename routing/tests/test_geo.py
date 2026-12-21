import numpy as np
import polyline
import pytest
from hypothesis import given
from hypothesis import strategies as st

from routing.engine.geo import (
    chord_to_miles,
    decode_polyline,
    haversine_miles,
    miles_to_chord,
    resample_route,
    to_unit_vectors,
)
from routing.tests.conftest import load_fixture


def distance(a: tuple[float, float], b: tuple[float, float]) -> float:
    return float(haversine_miles(np.array(a[0]), np.array(a[1]), np.array(b[0]), np.array(b[1])))


@pytest.mark.parametrize(
    ("a", "b", "expected_miles"),
    [
        ((40.7128, -74.0060), (34.0522, -118.2437), 2445.6),  # New York - Los Angeles
        ((41.8781, -87.6298), (39.7684, -86.1581), 164.9),  # Chicago - Indianapolis
        ((32.7767, -96.7970), (32.7767, -96.7970), 0.0),  # same point
    ],
)
def test_haversine_matches_known_great_circle_distances(
    a: tuple[float, float], b: tuple[float, float], expected_miles: float
) -> None:
    assert distance(a, b) == pytest.approx(expected_miles, abs=1.0)


def test_resampling_is_even_and_matches_the_road_distance() -> None:
    points = np.array([[40.0, -100.0], [40.0, -99.0], [40.0, -98.0]])

    samples, sample_miles = resample_route(points, distance_miles=120.0, spacing_miles=0.5)

    assert sample_miles[0] == 0.0
    assert sample_miles[-1] == pytest.approx(120.0)
    assert np.allclose(np.diff(sample_miles[:-1]), 0.5)
    assert samples[0] == pytest.approx([40.0, -100.0])
    assert samples[-1] == pytest.approx([40.0, -98.0])


def test_chord_and_miles_convert_both_ways() -> None:
    assert float(chord_to_miles(np.array(miles_to_chord(10.0)))) == pytest.approx(10.0)


def test_unit_vectors_have_length_one() -> None:
    vectors = to_unit_vectors(np.array([0.0, 45.0, -89.9]), np.array([0.0, -120.0, 179.0]))

    assert np.linalg.norm(vectors, axis=1) == pytest.approx([1.0, 1.0, 1.0])


def test_polyline_decoder_matches_the_reference_library_on_a_real_route() -> None:
    encoded = load_fixture("osrm_new_york_los_angeles.json")["routes"][0]["geometry"]

    assert np.allclose(decode_polyline(encoded), np.array(polyline.decode(encoded)))


@given(
    st.lists(st.tuples(st.floats(-89.9, 89.9), st.floats(-179.9, 179.9)), min_size=1, max_size=50)
)
def test_polyline_decoder_round_trips_random_points(points: list[tuple[float, float]]) -> None:
    decoded = decode_polyline(polyline.encode(points))

    assert np.allclose(decoded, np.round(np.array(points), 5), atol=1e-5)


def test_polyline_decoder_handles_an_empty_string() -> None:
    assert decode_polyline("").shape == (0, 2)
