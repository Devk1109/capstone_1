"""
coordinate_conversion.py
========================
High-precision coordinate reference frame transformations for satellite orbital mechanics:
1. ECI (TEME / J2000) -> ECEF via Greenwich Mean Sidereal Time (GMST) rotation
2. ECEF -> True Geodetic WGS-84 (Latitude, Longitude, Altitude) via Bowring's Closed-Form Algorithm
3. Geodetic WGS-84 -> ECEF Bidirectional Mapping

Note: Real maps, GPS, Leaflet, and remote sensing imagery use GEODETIC latitude (referenced
to the WGS-84 ellipsoid normal). Geocentric latitude introduces up to 21.4 km of error at
mid-latitudes, which Bowring's algorithm completely resolves (< 0.1 mm precision).
"""

from datetime import datetime, timezone
import math
import numpy as np

# WGS-84 Ellipsoid Constants
WGS84_A = 6378.137              # Semi-major axis (equatorial radius), km
WGS84_B = 6356.752314245        # Semi-minor axis (polar radius), km
WGS84_F = 1.0 / 298.257223563   # Flattening
WGS84_E2 = 2.0 * WGS84_F - WGS84_F**2       # First eccentricity squared (~0.00669437999014)
WGS84_EP2 = (WGS84_A**2 - WGS84_B**2) / (WGS84_B**2)  # Second eccentricity squared (~0.00673949674228)

OMEGA_EARTH = 7.2921151467e-5   # Earth nominal rotation rate, rad/s


def compute_gmst_rad(timestamp: datetime) -> float:
    """
    Compute Greenwich Mean Sidereal Time (GMST) in radians for a given UTC datetime.
    Uses high-precision IAU-82 / FK5 polynomial.
    """
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)

    # Convert to UTC POSIX timestamp
    posix_sec = timestamp.timestamp()
    jd = posix_sec / 86400.0 + 2440587.5

    # Julian centuries from J2000.0 (JD 2451545.0)
    T = (jd - 2451545.0) / 36525.0

    # GMST in seconds of time (IAU-82)
    gmst_sec = (
        67310.54841
        + (876600.0 * 3600.0 + 8640184.812866) * T
        + 0.093104 * T**2
        - 6.2e-6 * T**3
    )

    # 1 second of time = 1/240 degrees = pi / 43200 radians
    gmst_rad = ((gmst_sec % 86400.0) / 86400.0) * 2.0 * math.pi
    if gmst_rad < 0.0:
        gmst_rad += 2.0 * math.pi

    return gmst_rad


def eci_to_ecef(position_eci, velocity_eci, timestamp: datetime):
    """
    Convert ECI (TEME) position and velocity vectors to ECEF frame.
    Accounts for Earth diurnal rotation during orbital pass.
    """
    x, y, z = position_eci
    vx, vy, vz = velocity_eci

    theta = compute_gmst_rad(timestamp)
    cos_t = math.cos(theta)
    sin_t = math.sin(theta)

    # Rotation matrix around Z-axis by +GMST: r_ecef = R_z(theta) * r_eci
    rotation = np.array([
        [ cos_t,  sin_t, 0.0],
        [-sin_t,  cos_t, 0.0],
        [   0.0,    0.0, 1.0]
    ], dtype=np.float64)

    r_eci_vec = np.array([x, y, z], dtype=np.float64)
    v_eci_vec = np.array([vx, vy, vz], dtype=np.float64)

    position_ecef = rotation @ r_eci_vec

    # Velocity transformation: v_ecef = R * v_eci - omega x r_ecef
    omega_vec = np.array([0.0, 0.0, OMEGA_EARTH], dtype=np.float64)
    velocity_ecef = (rotation @ v_eci_vec) - np.cross(omega_vec, position_ecef)

    return position_ecef, velocity_ecef


def ecef_to_geodetic_wgs84(point):
    """
    Convert ECEF Cartesian coordinates [x, y, z] in km to true WGS-84 Geodetic
    coordinates: (latitude_deg, longitude_deg, altitude_km).

    Uses Bowring's closed-form algorithm (1976), which provides sub-millimeter
    accuracy across all latitudes.
    """
    x, y, z = float(point[0]), float(point[1]), float(point[2])

    p = math.hypot(x, y)
    if p < 1e-12:
        # Exactly on the pole
        lat = 90.0 if z >= 0.0 else -90.0
        lon = 0.0
        alt = abs(z) - WGS84_B
        return lat, lon, alt

    # Parametric angle theta
    theta = math.atan2(z * WGS84_A, p * WGS84_B)

    sin_th = math.sin(theta)
    cos_th = math.cos(theta)

    # Bowring's closed-form geodetic latitude
    phi = math.atan2(
        z + WGS84_EP2 * WGS84_B * (sin_th**3),
        p - WGS84_E2 * WGS84_A * (cos_th**3)
    )

    lon = math.atan2(y, x)

    # Prime vertical radius of curvature
    sin_phi = math.sin(phi)
    cos_phi = math.cos(phi)
    N = WGS84_A / math.sqrt(1.0 - WGS84_E2 * sin_phi * sin_phi)

    # Ellipsoidal height
    alt = (p / cos_phi) - N if abs(cos_phi) > 1e-6 else (abs(z) / abs(sin_phi)) - N * (1.0 - WGS84_E2)

    lat_deg = math.degrees(phi)
    lon_deg = math.degrees(lon)

    # Normalize longitude to [-180, 180]
    lon_deg = (lon_deg + 180.0) % 360.0 - 180.0

    return lat_deg, lon_deg, alt


def ecef_to_geodetic_vectorized(points):
    """
    Vectorized Bowring's geodetic transformation.
    points: np.ndarray of shape (..., 3) containing [x, y, z] in km.
    Returns: (lat_deg, lon_deg, alt_km) arrays with matching shape (...).
    """
    pts = np.asarray(points, dtype=np.float64)
    x = pts[..., 0]
    y = pts[..., 1]
    z = pts[..., 2]

    p = np.hypot(x, y)
    theta = np.arctan2(z * WGS84_A, p * WGS84_B)

    sin_th = np.sin(theta)
    cos_th = np.cos(theta)

    phi = np.arctan2(
        z + WGS84_EP2 * WGS84_B * (sin_th**3),
        p - WGS84_E2 * WGS84_A * (cos_th**3)
    )
    lon = np.arctan2(y, x)

    lat_deg = np.degrees(phi)
    lon_deg = (np.degrees(lon) + 180.0) % 360.0 - 180.0

    sin_phi = np.sin(phi)
    cos_phi = np.cos(phi)
    N = WGS84_A / np.sqrt(1.0 - WGS84_E2 * sin_phi * sin_phi)

    alt = np.where(
        np.abs(cos_phi) > 1e-6,
        (p / cos_phi) - N,
        (np.abs(z) / (np.abs(sin_phi) + 1e-12)) - N * (1.0 - WGS84_E2)
    )

    return lat_deg, lon_deg, alt


def ecef_to_latlon(point, geodetic=True):
    """
    Convert ECEF coordinates to (latitude_deg, longitude_deg).

    Parameters:
        point    : [x, y, z] in km
        geodetic : If True (default), computes true WGS-84 geodetic latitude.
                   If False, computes geocentric spherical latitude.
    """
    if geodetic:
        lat, lon, _ = ecef_to_geodetic_wgs84(point)
        return lat, lon

    # Legacy geocentric calculation
    x, y, z = float(point[0]), float(point[1]), float(point[2])
    lon = math.degrees(math.atan2(y, x))
    lat = math.degrees(math.atan2(z, math.hypot(x, y)))
    lon = (lon + 180.0) % 360.0 - 180.0
    return lat, lon


def geodetic_to_ecef(lat_deg: float, lon_deg: float, alt_km: float = 0.0) -> np.ndarray:
    """
    Convert WGS-84 Geodetic coordinates (lat, lon, alt) to ECEF Cartesian [x, y, z] in km.
    """
    phi = math.radians(lat_deg)
    lam = math.radians(lon_deg)

    sin_phi = math.sin(phi)
    cos_phi = math.cos(phi)
    sin_lam = math.sin(lam)
    cos_lam = math.cos(lam)

    N = WGS84_A / math.sqrt(1.0 - WGS84_E2 * sin_phi * sin_phi)

    x = (N + alt_km) * cos_phi * cos_lam
    y = (N + alt_km) * cos_phi * sin_lam
    z = (N * (1.0 - WGS84_E2) + alt_km) * sin_phi

    return np.array([x, y, z], dtype=np.float64)