"""
sensor_geometry.py
==================
Sensor geometric frame modeling and look-vector synthesis for AVHRR/3
on NOAA-18 and NOAA-19 polar orbiting spacecraft.

Supports:
1. Geodetic Nadir (ellipsoidal local vertical, matching satellite horizon sensors)
2. Geocentric Nadir (Earth center pointing)
3. Strictly orthonormal Local Vertical Local Horizontal (LVLH) sensor frame
4. Exact AVHRR/3 cross-track scan angle mapping (-55.37° to +55.37°)
"""

import math
import numpy as np

# WGS-84 Ellipsoid semi-axes
WGS84_A = 6378.137        # km
WGS84_B = 6356.752314245  # km

# AVHRR/3 Optical Parameters
AVHRR_SCAN_MIN_DEG = -55.37  # degrees (standard active scan angle edge)
AVHRR_SCAN_MAX_DEG = 55.37   # degrees (standard active scan angle edge)
AVHRR_IFOV_MRAD = 1.3        # milliradians (~1.1 km at nadir)

# NOAA KLM User's Guide Section 4.2 / Table 4.2.3-1: APT Linearization Algorithm Breakpoints
# The MIRP (Manipulated Information Rate Processor) maps 2048 raw HRPT samples into 909 APT words
# using 5 distinct compression zones to maintain ~uniform ground resolution across the swath.
MIRP_U_BREAKS = np.array([0.0, 121.0, 183.0, 266.0, 376.0, 533.0, 643.0, 726.0, 788.0, 908.0], dtype=np.float64)
MIRP_THETA_BREAKS = np.array([-55.37, -48.84, -43.83, -34.83, -16.98, 16.98, 34.83, 43.83, 48.84, 55.37], dtype=np.float64)


def get_active_pixel_bounds(image_width: int):
    """
    Determine the active Earth imaging column boundaries and sensor mode.
    
    Standard NOAA AVHRR image formats:
    - 1040 px: Full APT transmission line (0..47 = Sync & Space, 48..956 = 909 Active Video, 957..1039 = Telemetry)
    - 909 px: Pre-cropped APT active video
    - 2048 px: Full HRPT digital data (uncompressed linear angular mirror scan)
    
    Returns:
        (col_min, col_max, is_apt_mirp)
    """
    if image_width == 940:
        # Cut image: 50 px removed on left and 50 px removed on right from raw 1040 APT frame
        # Active Earth video covers columns 0.0 to 906.0 (corresponding to 48..956 in raw).
        # col_min=-2.0, col_max=906.0 ensures u = (x - (-2.0)) / 908.0 * 908.0 = x + 2.0
        # which exactly matches raw detector index u = (x_raw - 48.0) = (x + 50 - 48) = x + 2.0.
        return -2.0, 906.0, True
    elif image_width == 1040:
        return 48.0, 956.0, True
    elif image_width == 909:
        return 0.0, 908.0, True
    elif 920 <= image_width <= 960:
        # Cut image with minor variations
        return -2.0, float(image_width - 34), True
    elif 950 <= image_width <= 1100:
        # Generic APT with minor padding or crop: scale proportionally to 1040
        scale = float(image_width) / 1040.0
        return 48.0 * scale, 956.0 * scale, True
    elif image_width >= 2000:
        # HRPT raw digital format: full width is active, scanning mirror is constant angular rate
        return 0.0, float(image_width - 1), False
    else:
        # Generic image: default to full width with linear scan
        return 0.0, float(image_width - 1), False


def pixel_to_scan_angle(
    x,
    image_width: int,
    scan_min_deg: float = AVHRR_SCAN_MIN_DEG,
    scan_max_deg: float = AVHRR_SCAN_MAX_DEG
):
    """
    Map an image column pixel index x to the AVHRR cross-track optical scan angle in degrees.
    Automatically accounts for NOAA KLM MIRP piecewise linearization for APT transmissions.
    Supports scalars and NumPy arrays.
    """
    col_min, col_max, is_apt = get_active_pixel_bounds(image_width)
    x_arr = np.asarray(x, dtype=np.float64)

    if is_apt:
        # Normalized active coordinate u in [0, 908]
        u = (x_arr - col_min) / max(col_max - col_min, 1e-6) * 908.0
        theta = np.interp(u, MIRP_U_BREAKS, MIRP_THETA_BREAKS)
    else:
        # Linear angular scanning (HRPT or generic)
        frac = (x_arr - col_min) / max(col_max - col_min, 1e-6)
        theta = scan_min_deg + frac * (scan_max_deg - scan_min_deg)

    if np.isscalar(x):
        return float(theta)
    return theta


def scan_angle_to_pixel(
    theta_deg,
    image_width: int,
    scan_min_deg: float = AVHRR_SCAN_MIN_DEG,
    scan_max_deg: float = AVHRR_SCAN_MAX_DEG
):
    """
    Inverse mapping: given a scan angle theta in degrees, return the image column index.
    Supports scalars and NumPy arrays.
    """
    col_min, col_max, is_apt = get_active_pixel_bounds(image_width)
    theta_arr = np.asarray(theta_deg, dtype=np.float64)

    if is_apt:
        u = np.interp(theta_arr, MIRP_THETA_BREAKS, MIRP_U_BREAKS)
        x = col_min + (u / 908.0) * (col_max - col_min)
    else:
        frac = (theta_arr - scan_min_deg) / max(scan_max_deg - scan_min_deg, 1e-6)
        x = col_min + frac * (col_max - col_min)

    if np.isscalar(theta_deg):
        return float(x)
    return x


def normalize(vector: np.ndarray) -> np.ndarray:
    """Normalize a 3D vector to unit length."""
    v = np.asarray(vector, dtype=np.float64)
    norm = np.linalg.norm(v)
    if norm < 1e-15:
        return v
    return v / norm


def create_sensor_frame(position_ecef, velocity_ecef, geodetic_nadir: bool = True, use_orbit_velocity: bool = True):
    """
    Construct the orthonormal sensor attitude frame in ECEF coordinates.

    Parameters:
        position_ecef      : [x, y, z] in km (satellite position)
        velocity_ecef      : [vx, vy, vz] in km/s (satellite velocity)
        geodetic_nadir     : If True (recommended for highest accuracy), nadir is aligned
                             with the outward normal of the WGS-84 ellipsoid (local geodetic vertical).
                             If False, nadir points toward the geocenter (-r_ecef).
        use_orbit_velocity : If True (default for unsteered spacecraft like NOAA POES / AVHRR), converts
                             ECEF ground-relative velocity to physical orbital flight velocity in the ECEF
                             frame by removing Earth's diurnal rotational velocity component. This eliminates
                             the spurious ~3.56° yaw skew across the wide swath.

    Returns:
        nadir       : unit vector (Z_hat) pointing towards the Earth surface
        along_track : unit vector (X_hat) pointing along the satellite flight direction
        cross_track : unit vector (Y_hat) pointing across the satellite ground track (scan plane)
    """
    pos = np.asarray(position_ecef, dtype=np.float64)
    vel = np.asarray(velocity_ecef, dtype=np.float64)

    if use_orbit_velocity:
        omega_vec = np.array([0.0, 0.0, 7.2921151467e-5], dtype=np.float64)
        vel = vel + np.cross(omega_vec, pos)

    if geodetic_nadir:
        # Ellipsoid normal: grad(x^2/a^2 + y^2/a^2 + z^2/b^2) = [2x/a^2, 2y/a^2, 2z/b^2]
        inv_a2 = 1.0 / (WGS84_A * WGS84_A)
        inv_b2 = 1.0 / (WGS84_B * WGS84_B)
        normal = np.array([
            pos[0] * inv_a2,
            pos[1] * inv_a2,
            pos[2] * inv_b2
        ], dtype=np.float64)
        nadir = normalize(-normal)
    else:
        # Geocentric nadir
        nadir = normalize(-pos)

    # Cross-track axis (Y_hat): perpendicular to orbital flight velocity and nadir.
    # Note: For descending pass (North->South), vel x nadir points Eastward (image right).
    cross_track = normalize(np.cross(vel, nadir))

    # Along-track axis (X_hat): strictly orthonormalized via Gram-Schmidt
    along_track = normalize(np.cross(nadir, cross_track))

    return nadir, along_track, cross_track


def generate_scan_angles(num_samples: int = 2048, scan_min_deg: float = AVHRR_SCAN_MIN_DEG, scan_max_deg: float = AVHRR_SCAN_MAX_DEG) -> np.ndarray:
    """
    Generate an array of uniform scan angles spanning the sensor swath.
    """
    return np.linspace(scan_min_deg, scan_max_deg, num_samples, dtype=np.float64)


def generate_look_vectors(nadir: np.ndarray, cross_track: np.ndarray, scan_angles_deg: np.ndarray) -> np.ndarray:
    """
    Compute 3D unit look vectors for an array of scan angles in the nadir/cross-track plane.
    """
    angles_rad = np.radians(scan_angles_deg)
    cos_a = np.cos(angles_rad)[:, np.newaxis]
    sin_a = np.sin(angles_rad)[:, np.newaxis]

    look_vectors = cos_a * nadir[np.newaxis, :] + sin_a * cross_track[np.newaxis, :]
    norms = np.linalg.norm(look_vectors, axis=1, keepdims=True)
    return look_vectors / norms


def pixel_to_look_vector(
    x: float,
    image_width: int,
    nadir: np.ndarray,
    cross_track: np.ndarray,
    along_track: np.ndarray = None,
    pitch_offset_deg: float = 0.0,
    scan_min_deg: float = AVHRR_SCAN_MIN_DEG,
    scan_max_deg: float = AVHRR_SCAN_MAX_DEG
) -> np.ndarray:
    """
    Compute the unit look vector for an individual pixel column x.
    Optionally supports pitch / along-track pointing offset.
    """
    theta_deg = pixel_to_scan_angle(x, image_width, scan_min_deg, scan_max_deg)
    theta = math.radians(theta_deg)

    vec = math.cos(theta) * nadir + math.sin(theta) * cross_track

    if pitch_offset_deg != 0.0 and along_track is not None:
        delta = math.radians(pitch_offset_deg)
        vec = math.cos(delta) * vec + math.sin(delta) * along_track

    return normalize(vec)