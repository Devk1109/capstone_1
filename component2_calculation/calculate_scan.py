"""Public scan-calculation entry point."""

from datetime import datetime

from .geolocation_service import GeolocationService


def calculate_scan(
    tle_line1: str,
    tle_line2: str,
    scan_time: datetime,
    num_samples: int = 2048,
    geolocator: GeolocationService | None = None,
) -> list[tuple[float | None, float | None]]:
    """Calculate the ground coordinates for every sample in a scan."""
    service = geolocator or GeolocationService()
    return service.geolocate_scan(
        tle_line1, tle_line2, scan_time, num_samples
    )
