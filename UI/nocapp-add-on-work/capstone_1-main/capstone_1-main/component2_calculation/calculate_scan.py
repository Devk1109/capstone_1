"""
calculate_scan.py
=================
Geolocate an entire AVHRR cross-track scanline at a specific observation timestamp
using high-precision SGP4 orbit propagation, WGS-84 oblate ellipsoid ray tracing,
and Bowring geodetic coordinate transformation.
"""

from datetime import datetime
import numpy as np

from .sgp4_propagation import propagate_satellite
from .coordinate_conversion import eci_to_ecef, ecef_to_latlon, ecef_to_geodetic_wgs84
from .sensor_geometry import (
    create_sensor_frame,
    generate_scan_angles,
    generate_look_vectors,
    pixel_to_look_vector,
    AVHRR_SCAN_MIN_DEG,
    AVHRR_SCAN_MAX_DEG
)
from .earth_intersection import ray_ellipsoid_intersection_wgs84, ray_sphere_intersection


def calculate_scan(
    tle_line1: str,
    tle_line2: str,
    scan_time: datetime,
    num_samples: int = 2048,
    earth_model: str = "wgs84",
    geodetic_nadir: bool = True
):
    """
    Calculate geographic ground coordinates (lat, lon) for a full cross-track scanline.

    Parameters:
        tle_line1      : TLE line 1 string
        tle_line2      : TLE line 2 string
        scan_time      : UTC observation timestamp
        num_samples    : Number of scan samples across swath (e.g. 1040 for APT, 2048 for HRPT)
        earth_model    : 'wgs84' (default, maximum precision) or 'sphere'
        geodetic_nadir : Align boresight with WGS-84 ellipsoid normal (True) or geocentric (False)

    Returns:
        coordinates : list of (latitude_deg, longitude_deg) tuples along the scanline
    """
    # 1. SGP4 Propagation (ECI)
    position_eci, velocity_eci = propagate_satellite(
        tle_line1,
        tle_line2,
        scan_time
    )

    # 2. ECI -> ECEF Frame Transformation
    position_ecef, velocity_ecef = eci_to_ecef(
        position_eci,
        velocity_eci,
        scan_time
    )

    # 3. Sensor Attitude Frame
    nadir, along_track, cross_track = create_sensor_frame(
        position_ecef,
        velocity_ecef,
        geodetic_nadir=geodetic_nadir
    )

    # 4. Generate Scan Angles
    scan_angles = generate_scan_angles(
        num_samples=num_samples,
        scan_min_deg=AVHRR_SCAN_MIN_DEG,
        scan_max_deg=AVHRR_SCAN_MAX_DEG
    )

    # 5. Look Vectors
    look_vectors = generate_look_vectors(
        nadir,
        cross_track,
        scan_angles
    )

    # 6. Earth Intersection (WGS-84 Ellipsoid or Sphere)
    use_sphere = str(earth_model).lower() == "sphere"
    intersect_fn = ray_sphere_intersection if use_sphere else ray_ellipsoid_intersection_wgs84

    coordinates = []

    for look_vector in look_vectors:
        point = intersect_fn(
            position_ecef,
            look_vector
        )

        if point is None:
            coordinates.append((None, None))
            continue

        lat, lon = ecef_to_latlon(point, geodetic=not use_sphere)
        coordinates.append((lat, lon))

    return coordinates


def geolocate_pixel_direct(
    tle_line1: str,
    tle_line2: str,
    image_start_time: datetime,
    row: float,
    col: float,
    image_width: int = 1040,
    line_rate_hz: float = 2.0,
    earth_model: str = "wgs84",
    geodetic_nadir: bool = True
):
    """
    Directly geolocate an individual image pixel (row, col) to high-precision WGS-84 lat/lon.

    row          : 0-indexed row (time offset = row / line_rate_hz seconds)
    col          : 0-indexed column (scan angle mapped across FOV)
    line_rate_hz : Scan rate in lines/second (2.0 Hz for NOAA APT)
    """
    from datetime import timedelta
    pixel_time = image_start_time + timedelta(seconds=float(row) / float(line_rate_hz))

    pos_eci, vel_eci = propagate_satellite(tle_line1, tle_line2, pixel_time)
    pos_ecef, vel_ecef = eci_to_ecef(pos_eci, vel_eci, pixel_time)
    nadir, along_track, cross_track = create_sensor_frame(pos_ecef, vel_ecef, geodetic_nadir=geodetic_nadir)

    look = pixel_to_look_vector(col, image_width, nadir, cross_track)

    use_sphere = str(earth_model).lower() == "sphere"
    intersect_fn = ray_sphere_intersection if use_sphere else ray_ellipsoid_intersection_wgs84
    ground_pt = intersect_fn(pos_ecef, look)

    if ground_pt is None:
        return None

    lat, lon, alt = ecef_to_geodetic_wgs84(ground_pt) if not use_sphere else (*ecef_to_latlon(ground_pt, geodetic=False), 0.0)
    sat_lat, sat_lon, sat_alt = ecef_to_geodetic_wgs84(pos_ecef)

    return {
        "time": pixel_time,
        "row": row,
        "col": col,
        "latitude": lat,
        "longitude": lon,
        "altitude_km": alt,
        "satellite_latitude": sat_lat,
        "satellite_longitude": sat_lon,
        "satellite_altitude_km": sat_alt,
        "ground_ecef": ground_pt.tolist()
    }