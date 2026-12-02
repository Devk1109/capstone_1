from datetime import datetime, timezone
from sgp4.api import Satrec


def propagate_satellite(tle_line1, tle_line2, timestamp):
    """
    Propagate NOAA-19 using SGP4.

    Parameters
    ----------
    tle_line1 : str
        First line of TLE
    tle_line2 : str
        Second line of TLE
    timestamp : datetime
        UTC time of the scan

    Returns
    -------
    position_eci : tuple
        Satellite position in km
    velocity_eci : tuple
        Satellite velocity in km/s
    """

    satellite = Satrec.twoline2rv(tle_line1, tle_line2)

    # Make sure time is UTC
    timestamp = timestamp.astimezone(timezone.utc)

    jd = timestamp.timestamp() / 86400.0 + 2440587.5

    jd_int = int(jd)
    jd_frac = jd - jd_int

    error_code, position_eci, velocity_eci = satellite.sgp4(
        jd_int,
        jd_frac
    )

    if error_code != 0:
        raise RuntimeError(
            f"SGP4 propagation failed with error code {error_code}"
        )

    return position_eci, velocity_eci