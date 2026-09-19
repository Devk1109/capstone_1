import numpy as np


EARTH_RADIUS = 6378.137  # km


def ray_sphere_intersection(
        satellite_position,
        look_vector
    ):

    S = np.array(satellite_position)
    L = np.array(look_vector)

    # Quadratic coefficients
    a = np.dot(L, L)

    b = 2 * np.dot(S, L)

    c = np.dot(S, S) - EARTH_RADIUS**2

    discriminant = b**2 - 4*a*c

    # No intersection
    if discriminant < 0:
        return None

    sqrt_disc = np.sqrt(discriminant)

    t1 = (-b - sqrt_disc) / (2*a)
    t2 = (-b + sqrt_disc) / (2*a)

    # We need the nearest positive intersection
    valid_t = [
        t for t in [t1, t2]
        if t > 0
    ]

    if not valid_t:
        return None

    t = min(valid_t)

    ground_point = S + t * L

    return ground_point