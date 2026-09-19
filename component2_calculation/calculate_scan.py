from .sgp4_propagation import propagate_satellite
from .coordinate_conversion import eci_to_ecef
from .sensor_geometry import (
    create_sensor_frame,
    generate_scan_angles,
    generate_look_vectors
)
from .earth_intersection import ray_sphere_intersection
from .coordinate_conversion import ecef_to_latlon


def calculate_scan(
        tle_line1,
        tle_line2,
        scan_time
    ):

    # -------------------------
    # 1. SGP4 PROPAGATION
    # -------------------------

    position_eci, velocity_eci = propagate_satellite(
        tle_line1,
        tle_line2,
        scan_time
    )

    # -------------------------
    # 2. ECI → ECEF
    # -------------------------

    position_ecef, velocity_ecef = eci_to_ecef(
        position_eci,
        velocity_eci,
        scan_time
    )

    # -------------------------
    # 3. SENSOR FRAME
    # -------------------------

    nadir, along_track, cross_track = create_sensor_frame(
        position_ecef,
        velocity_ecef
    )

    # -------------------------
    # 4. AVHRR SCAN ANGLES
    # -------------------------

    scan_angles = generate_scan_angles(
        num_samples=2048
    )

    # -------------------------
    # 5. LOOK VECTORS
    # -------------------------

    look_vectors = generate_look_vectors(
        nadir,
        cross_track,
        scan_angles
    )

    # -------------------------
    # 6. EARTH INTERSECTION
    # -------------------------

    coordinates = []

    for look_vector in look_vectors:

        point = ray_sphere_intersection(
            position_ecef,
            look_vector
        )

        if point is None:
            coordinates.append(
                (None, None)
            )
            continue

        latitude, longitude = ecef_to_latlon(point)

        coordinates.append(
            (latitude, longitude)
        )

    return coordinates