from datetime import timedelta
import numpy as np

from .sgp4_propagation import propagate_satellite
from .coordinate_conversion import eci_to_ecef


INDIA_LAT = 20.0
INDIA_LON = 78.0


def find_india_time(
        tle_line1,
        tle_line2,
        start_time,
        duration_minutes=20,
        step_seconds=10
    ):
    """
    Find the time when NOAA-19's nadir point
    is closest to the approximate center of India.
    """

    best_time = None
    best_distance = float("inf")
    best_lat = None
    best_lon = None

    number_of_steps = int(
        duration_minutes * 60 / step_seconds
    )

    for i in range(number_of_steps + 1):

        current_time = (
            start_time
            + timedelta(seconds=i * step_seconds)
        )

        # SGP4
        position_eci, velocity_eci = propagate_satellite(
            tle_line1,
            tle_line2,
            current_time
        )

        # ECI → ECEF
        position_ecef, velocity_ecef = eci_to_ecef(
            position_eci,
            velocity_eci,
            current_time
        )

        x, y, z = position_ecef

        # Satellite sub-point
        longitude = np.degrees(
            np.arctan2(y, x)
        )

        latitude = np.degrees(
            np.arctan2(
                z,
                np.sqrt(x**2 + y**2)
            )
        )

        # Approximate distance from India
        distance = np.sqrt(
            (latitude - INDIA_LAT)**2
            +
            (longitude - INDIA_LON)**2
        )

        if distance < best_distance:

            best_distance = distance
            best_time = current_time
            best_lat = latitude
            best_lon = longitude

    print("\n=================================")
    print("       INDIA PASS SEARCH")
    print("=================================")

    print(
        "Best time:",
        best_time
    )

    print(
        f"Satellite latitude : {best_lat:.6f}°"
    )

    print(
        f"Satellite longitude: {best_lon:.6f}°"
    )

    print(
        f"Distance from India center: "
        f"{best_distance:.6f}°"
    )

    print("=================================")

    return best_time