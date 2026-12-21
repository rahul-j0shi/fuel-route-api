"""Small geometry helpers on the Earth's surface. Pure NumPy, no Django."""

import numpy as np

from routing.constants import EARTH_RADIUS_MILES
from routing.engine.types import FloatArray


def haversine_miles(
    lat1: FloatArray, lon1: FloatArray, lat2: FloatArray, lon2: FloatArray
) -> FloatArray:
    """Return great-circle distances in miles, element by element (inputs in degrees)."""
    lat1, lon1, lat2, lon2 = (np.radians(a) for a in (lat1, lon1, lat2, lon2))
    h = (
        np.sin((lat2 - lat1) / 2) ** 2
        + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    )
    miles: FloatArray = 2 * EARTH_RADIUS_MILES * np.arcsin(np.sqrt(np.clip(h, 0.0, 1.0)))
    return miles


def resample_route(
    points: FloatArray, distance_miles: float, spacing_miles: float
) -> tuple[FloatArray, FloatArray]:
    """Return evenly spaced points along a route, and the route mile of each one.

    The routing service's road distance is the truth. Summing straight lines between the
    route's points comes out slightly short, so the sums are scaled to match it.
    """
    segment_miles = haversine_miles(points[:-1, 0], points[:-1, 1], points[1:, 0], points[1:, 1])
    cumulative = np.concatenate(([0.0], np.cumsum(segment_miles)))
    if cumulative[-1] > 0:
        cumulative *= distance_miles / cumulative[-1]

    sample_miles = np.append(np.arange(0.0, distance_miles, spacing_miles), distance_miles)
    lat = np.interp(sample_miles, cumulative, points[:, 0])
    lon = np.interp(sample_miles, cumulative, points[:, 1])
    return np.column_stack((lat, lon)), sample_miles


def to_unit_vectors(lat: FloatArray, lon: FloatArray) -> FloatArray:
    """Map (lat, lon) in degrees to 3-D points on a unit sphere.

    Straight-line distance between these points grows with distance along the Earth's
    surface, so a normal KD-tree finds true nearest neighbours with no lat/lon distortion.
    """
    lat_r, lon_r = np.radians(lat), np.radians(lon)
    return np.column_stack(
        (np.cos(lat_r) * np.cos(lon_r), np.cos(lat_r) * np.sin(lon_r), np.sin(lat_r))
    )


def miles_to_chord(miles: float) -> float:
    """Return the straight-line (chord) length on the unit sphere for a surface distance."""
    return float(2 * np.sin(miles / (2 * EARTH_RADIUS_MILES)))


def chord_to_miles(chord: FloatArray) -> FloatArray:
    return 2 * EARTH_RADIUS_MILES * np.arcsin(np.clip(chord / 2, 0.0, 1.0))


def decode_polyline(encoded: str, precision: int = 5) -> FloatArray:
    """Decode a Google encoded polyline into an (N, 2) array of (lat, lon).

    Same result as the `polyline` package, but vectorised with NumPy: about 6x faster on a
    35,000-point coast-to-coast route. Each character carries 5 bits of a number; a
    character below 32 ends the number. Numbers alternate lat, lon, as deltas.
    """
    if not encoded:
        return np.empty((0, 2), dtype=np.float64)
    chunks = np.frombuffer(encoded.encode("ascii"), dtype=np.uint8).astype(np.int64) - 63
    is_last = chunks < 32
    starts = np.flatnonzero(np.concatenate(([True], is_last[:-1])))
    number_of_each = np.cumsum(np.concatenate(([0], is_last[:-1].astype(np.int64))))
    bit_shift = 5 * (np.arange(chunks.size) - starts[number_of_each])
    values = np.add.reduceat((chunks & 31) << bit_shift, starts)
    deltas = np.where(values & 1, ~(values >> 1), values >> 1)
    if deltas.size % 2:
        raise ValueError("Encoded polyline has an odd number of values.")
    points: FloatArray = np.cumsum(deltas.reshape(-1, 2), axis=0) / 10.0**precision
    return points
