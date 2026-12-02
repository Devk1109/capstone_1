"""Coordinate the satellite-to-ground calculation for one scan line."""

from collections.abc import Callable
from datetime import datetime

import numpy as np

from .coordinate_conversion import OMEGA_EARTH, eci_to_ecef
from .wgs84_earth import ecef_to_wgs84_latlon, ray_wgs84_intersection
from .sensor_geometry import (
    generate_look_vectors,
    generate_scan_angles,
    pixel_to_scan_angle,
)
from .sgp4_propagation import propagate_satellite


Propagator = Callable[..., tuple]
CoordinateTransformer = Callable[..., tuple]
SensorFrameFactory = Callable[..., tuple]
LookVectorFactory = Callable[..., np.ndarray]
Intersection = Callable[..., np.ndarray | None]
CoordinateConverter = Callable[..., tuple[float, float]]
ScanAngleFactory = Callable[..., np.ndarray]
PixelAngleFactory = Callable[..., float | None]


def orbital_frame(pos, vel):
    """Return the inward geodetic vertical, scan and flight axes for ECEF states."""
    def _unit(values):
        return values / np.linalg.norm(values, axis=-1, keepdims=True)

    lat, lon = np.radians([ecef_to_wgs84_latlon(p) for p in pos]).T
    up = np.column_stack((np.cos(lat)*np.cos(lon), np.cos(lat)*np.sin(lon), np.sin(lat)))
    down = -up
    # NOAA unsteered orbital heading: undo the Earth-rate term introduced
    # by the ECEF velocity transform before defining the scan plane.
    orbit_velocity = vel + np.cross([0., 0., OMEGA_EARTH], pos)
    cross = _unit(np.cross(orbit_velocity, down))
    along = _unit(np.cross(down, cross))
    return down, cross, along, lat, lon


def _apt_sensor_frame(position_ecef, velocity_ecef):

    down, cross, along, _, _ = orbital_frame(
        np.asarray(position_ecef)[None, :], np.asarray(velocity_ecef)[None, :]
    )
    return down[0], along[0], cross[0]


class GeolocationService:
    """Orchestrate geolocation while allowing each calculation to be replaced."""

    def __init__(
        self,
        propagator: Propagator = propagate_satellite,
        coordinate_transformer: CoordinateTransformer = eci_to_ecef,
        sensor_frame_factory: SensorFrameFactory = _apt_sensor_frame,
        look_vector_factory: LookVectorFactory = generate_look_vectors,
        intersection: Intersection = ray_wgs84_intersection,
        coordinate_converter: CoordinateConverter = ecef_to_wgs84_latlon,
        scan_angle_factory: ScanAngleFactory = generate_scan_angles,
        pixel_angle_factory: PixelAngleFactory = pixel_to_scan_angle,
    ):
        self._propagator = propagator
        self._coordinate_transformer = coordinate_transformer
        self._sensor_frame_factory = sensor_frame_factory
        self._look_vector_factory = look_vector_factory
        self._intersection = intersection
        self._coordinate_converter = coordinate_converter
        self._scan_angle_factory = scan_angle_factory
        self._pixel_angle_factory = pixel_angle_factory

    def geolocate_scan(
        self,
        tle_line1: str,
        tle_line2: str,
        scan_time: datetime,
        num_samples: int = 2048,
    ) -> list[tuple[float | None, float | None]]:
        """Return latitude/longitude for each sample in one scan."""
        position_ecef, frame = self._sensor_geometry(
            tle_line1, tle_line2, scan_time
        )
        nadir, _, cross_track = frame
        angles = self._scan_angle_factory(num_samples)
        look_vectors = self._look_vector_factory(nadir, cross_track, angles)
        return [self._ground_coordinate(position_ecef, look) for look in look_vectors]

    def geolocate_image_row(
        self,
        tle_line1: str,
        tle_line2: str,
        scan_time: datetime,
        image_width: int,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Return latitude and longitude arrays for image columns in one row."""
        position_ecef, frame = self._sensor_geometry(tle_line1, tle_line2, scan_time)
        nadir, _, cross_track = frame
        latitudes = np.full(image_width, np.nan)
        longitudes = np.full(image_width, np.nan)

        for column in range(image_width):
            scan_angle = self._pixel_angle_factory(column, image_width)
            if scan_angle is None:
                continue
            angle = np.radians(scan_angle)
            look = np.cos(angle) * nadir + np.sin(angle) * cross_track
            look /= np.linalg.norm(look)
            latitude, longitude = self._ground_coordinate(position_ecef, look)
            if latitude is not None:
                latitudes[column] = latitude
                longitudes[column] = longitude
        return latitudes, longitudes

    def is_ascending(self, line1, line2, timestamp):
        """Positive local-north ground velocity identifies an ascending pass."""
        pos, vel = self._coordinate_transformer(
            *self._propagator(line1, line2, timestamp), timestamp
        )
        latitude, longitude = np.radians(ecef_to_wgs84_latlon(pos))
        north = np.array([-np.sin(latitude)*np.cos(longitude),
                          -np.sin(latitude)*np.sin(longitude), np.cos(latitude)])
        return np.dot(north, vel) > 0

    def _sensor_geometry(self, tle_line1: str, tle_line2: str, scan_time: datetime):
        position_eci, velocity_eci = self._propagator(tle_line1, tle_line2, scan_time)
        position_ecef, velocity_ecef = self._coordinate_transformer(
            position_eci, velocity_eci, scan_time
        )
        return position_ecef, self._sensor_frame_factory(position_ecef, velocity_ecef)

    def _ground_coordinate(self, position_ecef, look_vector):
        point = self._intersection(position_ecef, look_vector)
        if point is None:
            return None, None
        return self._coordinate_converter(point)
