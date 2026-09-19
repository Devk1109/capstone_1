import numpy as np


OMEGA_EARTH = 7.2921151467e-5  # rad/s


def eci_to_ecef(position_eci, velocity_eci, timestamp):
    """
    Convert ECI position and velocity to ECEF.

    Simplified Earth-rotation transformation.
    """

    x, y, z = position_eci
    vx, vy, vz = velocity_eci

    # Julian date
    jd = timestamp.timestamp() / 86400.0 + 2440587.5

    # Greenwich Mean Sidereal Time
    T = (jd - 2451545.0) / 36525.0

    gmst_deg = (
        280.46061837
        + 360.98564736629 * (jd - 2451545.0)
        + 0.000387933 * T**2
        - T**3 / 38710000.0
    )

    theta = np.deg2rad(gmst_deg % 360.0)

    rotation = np.array([
        [ np.cos(theta),  np.sin(theta), 0],
        [-np.sin(theta),  np.cos(theta), 0],
        [ 0,              0,             1]
    ])

    position_ecef = rotation @ np.array([
        x, y, z
    ])

    # Convert velocity consistently
    velocity_ecef = (
        rotation @ np.array([vx, vy, vz])
        - np.cross(
            np.array([0, 0, OMEGA_EARTH]),
            position_ecef
        )
    )

    return position_ecef, velocity_ecef

def ecef_to_latlon(point):

    x, y, z = point

    longitude = np.arctan2(y, x)

    latitude = np.arctan2(
        z,
        np.sqrt(x**2 + y**2)
    )

    latitude = np.rad2deg(latitude)
    longitude = np.rad2deg(longitude)

    return latitude, longitude