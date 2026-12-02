"""Ray intersection and coordinate conversion for the WGS-84 ellipsoid.

Distances are expressed in kilometres to match the SGP4 output used by this
project. Returned latitude and longitude are geodetic degrees.
"""

import numpy as np


WGS84_SEMI_MAJOR_KM = 6378.137
WGS84_SEMI_MINOR_KM = 6356.752314245
WGS84_FIRST_ECCENTRICITY_SQUARED = 1.0 - (
    WGS84_SEMI_MINOR_KM**2 / WGS84_SEMI_MAJOR_KM**2
)
WGS84_SECOND_ECCENTRICITY_SQUARED = (
    WGS84_SEMI_MAJOR_KM**2 - WGS84_SEMI_MINOR_KM**2
) / WGS84_SEMI_MINOR_KM**2


def ray_wgs84_intersection(
    satellite_position: np.ndarray,
    look_vector: np.ndarray,
) -> np.ndarray | None:
    """Return the nearest forward intersection of a ray with WGS-84."""
    satellite = np.asarray(satellite_position, dtype=float)
    look = np.asarray(look_vector, dtype=float)
    a2 = WGS84_SEMI_MAJOR_KM**2
    b2 = WGS84_SEMI_MINOR_KM**2

    quadratic_a = (look[0] ** 2 + look[1] ** 2) / a2 + look[2] ** 2 / b2
    quadratic_b = 2.0 * (
        (satellite[0] * look[0] + satellite[1] * look[1]) / a2
        + satellite[2] * look[2] / b2
    )
    quadratic_c = (
        (satellite[0] ** 2 + satellite[1] ** 2) / a2
        + satellite[2] ** 2 / b2
        - 1.0
    )
    discriminant = quadratic_b**2 - 4.0 * quadratic_a * quadratic_c
    if discriminant < 0.0:
        return None

    root = np.sqrt(discriminant)
    distances = (
        (-quadratic_b - root) / (2.0 * quadratic_a),
        (-quadratic_b + root) / (2.0 * quadratic_a),
    )
    forward = [distance for distance in distances if distance > 0.0]
    if not forward:
        return None
    return satellite + min(forward) * look


def ecef_to_wgs84_latlon(point: np.ndarray) -> tuple[float, float]:
    """Convert an ECEF point in kilometres to WGS-84 geodetic degrees."""
    x, y, z = np.asarray(point, dtype=float)
    longitude = np.arctan2(y, x)
    horizontal = np.hypot(x, y)
    theta = np.arctan2(
        z * WGS84_SEMI_MAJOR_KM,
        horizontal * WGS84_SEMI_MINOR_KM,
    )
    sin_theta, cos_theta = np.sin(theta), np.cos(theta)
    latitude = np.arctan2(
        z
        + WGS84_SECOND_ECCENTRICITY_SQUARED
        * WGS84_SEMI_MINOR_KM
        * sin_theta**3,
        horizontal
        - WGS84_FIRST_ECCENTRICITY_SQUARED
        * WGS84_SEMI_MAJOR_KM
        * cos_theta**3,
    )
    return float(np.rad2deg(latitude)), float(np.rad2deg(longitude))
