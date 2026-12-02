"""
earth_intersection.py
=====================
High-precision Earth intersection algorithms for satellite remote sensing.

Supports:
1. WGS-84 Oblate Ellipsoid Direct Analytical Ray Intersection (Maximum Accuracy)
   - Semi-major axis a = 6378.137 km (equatorial)
   - Semi-minor axis b = 6356.752314245 km (polar)
   - Eliminates up to 21.4 km of radial error and up to 50 km of swath-edge distortion
     present in spherical Earth approximations.
2. Vectorized WGS-84 Ellipsoid Ray Intersection for full scanlines and dense grids
3. Spherical Earth Model (Legacy / Fast baseline)
"""

import numpy as np

# WGS-84 Ellipsoid Parameters
WGS84_A = 6378.137             # Equatorial radius (semi-major axis), km
WGS84_B = 6356.752314245       # Polar radius (semi-minor axis), km
WGS84_F = 1.0 / 298.257223563  # Flattening
WGS84_E2 = 2.0 * WGS84_F - WGS84_F**2  # First eccentricity squared (~0.00669438)

# Legacy spherical radius
EARTH_RADIUS = 6378.137  # km


def ray_ellipsoid_intersection_wgs84(
    satellite_position,
    look_vector,
    a=WGS84_A,
    b=WGS84_B
):
    """
    Compute exact intersection of a line-of-sight ray with the WGS-84 oblate ellipsoid.

    Equation of WGS-84 ellipsoid in ECEF:
        (x^2 + y^2) / a^2 + z^2 / b^2 = 1

    Ray:
        P(t) = S + t * L, with t > 0

    Substituting P(t) into the ellipsoid equation yields:
        A * t^2 + B * t + C = 0
    where:
        A = (Lx^2 + Ly^2) / a^2 + Lz^2 / b^2
        B = 2 * ((Sx*Lx + Sy*Ly) / a^2 + Sz*Lz / b^2)
        C = (Sx^2 + Sy^2) / a^2 + Sz^2 / b^2 - 1

    Returns:
        np.ndarray [x, y, z] in ECEF (km), or None if the ray does not intersect Earth.
    """
    S = np.asarray(satellite_position, dtype=np.float64)
    L = np.asarray(look_vector, dtype=np.float64)

    norm_L = np.linalg.norm(L)
    if norm_L == 0:
        return None
    L = L / norm_L

    Sx, Sy, Sz = S[0], S[1], S[2]
    Lx, Ly, Lz = L[0], L[1], L[2]

    inv_a2 = 1.0 / (a * a)
    inv_b2 = 1.0 / (b * b)

    A_coeff = (Lx * Lx + Ly * Ly) * inv_a2 + (Lz * Lz) * inv_b2
    B_coeff = 2.0 * ((Sx * Lx + Sy * Ly) * inv_a2 + (Sz * Lz) * inv_b2)
    C_coeff = (Sx * Sx + Sy * Sy) * inv_a2 + (Sz * Sz) * inv_b2 - 1.0

    discriminant = B_coeff * B_coeff - 4.0 * A_coeff * C_coeff

    if discriminant < 0.0:
        return None  # Ray misses Earth horizon

    sqrt_disc = np.sqrt(discriminant)
    t1 = (-B_coeff - sqrt_disc) / (2.0 * A_coeff)
    t2 = (-B_coeff + sqrt_disc) / (2.0 * A_coeff)

    # Nearest positive intersection along forward ray
    valid_t = [t for t in (t1, t2) if t > 0.0]
    if not valid_t:
        return None

    t_min = min(valid_t)
    return S + t_min * L


def ray_ellipsoid_intersection_vectorized(
    satellite_position,
    look_vectors,
    a=WGS84_A,
    b=WGS84_B
):
    """
    Vectorized analytical WGS-84 ray-ellipsoid intersection.
    Handles look_vectors of shape (N, 3) simultaneously in C-speed with NumPy.

    Returns:
        points : np.ndarray of shape (N, 3) with ECEF ground coordinates (km).
                 Points with no Earth intersection will contain np.nan.
    """
    S = np.asarray(satellite_position, dtype=np.float64)
    L = np.asarray(look_vectors, dtype=np.float64)

    # Normalize vectors
    norms = np.linalg.norm(L, axis=-1, keepdims=True)
    norms[norms == 0] = 1.0
    L_unit = L / norms

    if S.ndim == 1:
        Sx, Sy, Sz = S[0], S[1], S[2]
    else:
        Sx, Sy, Sz = S[..., 0], S[..., 1], S[..., 2]
    Lx = L_unit[..., 0]
    Ly = L_unit[..., 1]
    Lz = L_unit[..., 2]

    inv_a2 = 1.0 / (a * a)
    inv_b2 = 1.0 / (b * b)

    A = (Lx * Lx + Ly * Ly) * inv_a2 + (Lz * Lz) * inv_b2
    B = 2.0 * ((Sx * Lx + Sy * Ly) * inv_a2 + (Sz * Lz) * inv_b2)
    C = (Sx * Sx + Sy * Sy) * inv_a2 + (Sz * Sz) * inv_b2 - 1.0

    disc = B * B - 4.0 * A * C
    valid = disc >= 0.0

    sqrt_disc = np.sqrt(np.maximum(disc, 0.0))
    t1 = (-B - sqrt_disc) / (2.0 * A)
    t2 = (-B + sqrt_disc) / (2.0 * A)

    # We need smallest positive t
    # If t1 > 0, t1 is the closest intersection
    t = np.where(valid & (t1 > 0.0), t1, np.where(valid & (t2 > 0.0), t2, np.nan))

    points = S + t[..., np.newaxis] * L_unit
    return points


def ray_sphere_intersection(
    satellite_position,
    look_vector,
    radius=EARTH_RADIUS
):
    """
    Compute intersection of a look ray with a spherical Earth model.
    (Kept for backward compatibility and model comparison).
    """
    S = np.asarray(satellite_position, dtype=np.float64)
    L = np.asarray(look_vector, dtype=np.float64)

    norm_L = np.linalg.norm(L)
    if norm_L == 0:
        return None
    L = L / norm_L

    a = np.dot(L, L)
    b = 2.0 * np.dot(S, L)
    c = np.dot(S, S) - radius**2

    discriminant = b**2 - 4.0 * a * c
    if discriminant < 0.0:
        return None

    sqrt_disc = np.sqrt(discriminant)
    t1 = (-b - sqrt_disc) / (2.0 * a)
    t2 = (-b + sqrt_disc) / (2.0 * a)

    valid_t = [t for t in (t1, t2) if t > 0.0]
    if not valid_t:
        return None

    t = min(valid_t)
    return S + t * L


def ray_earth_intersection(
    satellite_position,
    look_vector,
    model="wgs84"
):
    """
    Unified Earth intersection dispatcher.
    model: 'wgs84' (default, highest accuracy) or 'sphere' (legacy baseline).
    """
    if str(model).lower() == "sphere":
        return ray_sphere_intersection(satellite_position, look_vector)
    return ray_ellipsoid_intersection_wgs84(satellite_position, look_vector)