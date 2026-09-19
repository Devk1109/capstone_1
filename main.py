from datetime import datetime, timezone
import numpy as np

from component1_tle.tle_selector import select_tle

from component2_calculation.sgp4_propagation import (
    propagate_satellite
)

from component2_calculation.coordinate_conversion import (
    eci_to_ecef,
    ecef_to_latlon
)

from component2_calculation.sensor_geometry import (
    create_sensor_frame,
    generate_scan_angles,
    generate_look_vectors,
    pixel_to_scan_angle
)

from component2_calculation.earth_intersection import (
    ray_sphere_intersection
)

from component3_mapping.image_reader import (
    read_image
)


# ============================================================
# INPUT
# ============================================================

IMAGE_FILE = (
    "images/NOAA19 2023-10-06  10-07AM "
    "HVCT False color Elevaton 53.jpg"
)

TLE_FILE = "tle/TLE_archive.txt"


# ============================================================
# IMAGE TIME
# ============================================================

IMAGE_START = datetime(
    2023,
    10,
    6,
    4,
    21,
    28,
    tzinfo=timezone.utc
)


# ============================================================
# LOAD IMAGE
# ============================================================

image, image_array = read_image(
    IMAGE_FILE
)

IMAGE_WIDTH = image.width
IMAGE_HEIGHT = image.height


print("=" * 70)
print("NOAA-19 WXTOIMG GEOLOCATION")
print("=" * 70)

print(
    "Image size:",
    IMAGE_WIDTH,
    "x",
    IMAGE_HEIGHT
)

print(
    "Image start:",
    IMAGE_START
)

print(
    "Image line rate: 2 lines/sec"
)

print(
    "Approximate image duration:",
    IMAGE_HEIGHT / 2.0,
    "seconds"
)


# ============================================================
# COMPONENT 1
# SELECT CLOSEST TLE
# ============================================================

TLE_LINE1, TLE_LINE2 = select_tle(
    TLE_FILE,
    IMAGE_START
)


print("\nSelected TLE:")
print(TLE_LINE1)
print(TLE_LINE2)


# ============================================================
# IMAGE ROW → TIME
# ============================================================

def row_to_time(row):

    seconds = row / 2.0

    from datetime import timedelta

    return (
        IMAGE_START
        +
        timedelta(
            seconds=seconds
        )
    )


# ============================================================
# GEOLOCATE ONE IMAGE ROW
# ============================================================

def geolocate_row(row):

    # --------------------------------------------------------
    # Row time
    # --------------------------------------------------------

    timestamp = row_to_time(row)

    # --------------------------------------------------------
    # SGP4
    # --------------------------------------------------------

    position_eci, velocity_eci = (
        propagate_satellite(
            TLE_LINE1,
            TLE_LINE2,
            timestamp
        )
    )

    # --------------------------------------------------------
    # ECI → ECEF
    # --------------------------------------------------------

    position_ecef, velocity_ecef = (
        eci_to_ecef(
            position_eci,
            velocity_eci,
            timestamp
        )
    )

    # --------------------------------------------------------
    # Sensor frame
    # --------------------------------------------------------

    nadir, along_track, cross_track = (
        create_sensor_frame(
            position_ecef,
            velocity_ecef
        )
    )

    latitudes = np.full(
        IMAGE_WIDTH,
        np.nan
    )

    longitudes = np.full(
        IMAGE_WIDTH,
        np.nan
    )

    # --------------------------------------------------------
    # Process every image column
    # --------------------------------------------------------

    for x in range(IMAGE_WIDTH):

        angle_deg = pixel_to_scan_angle(
            x,
            IMAGE_WIDTH
        )

        angle = np.radians(
            angle_deg
        )

        # Look vector
        look = (
            np.cos(angle) * nadir
            +
            np.sin(angle) * cross_track
        )

        look /= np.linalg.norm(
            look
        )

        # Earth intersection
        ground = ray_sphere_intersection(
            position_ecef,
            look
        )

        if ground is None:
            continue

        lat, lon = ecef_to_latlon(
            ground
        )

        latitudes[x] = lat
        longitudes[x] = lon

    return (
        timestamp,
        latitudes,
        longitudes
    )


# ============================================================
# SELECTED ROWS
# ============================================================

print("\nCalculating selected image rows...")

selected_rows = [
    0,
    200,
    400,
    600,
    800,
    1000,
    1200,
    1400,
    IMAGE_HEIGHT - 1
]


for row in selected_rows:

    timestamp, lat, lon = (
        geolocate_row(row)
    )

    center = IMAGE_WIDTH // 2

    print("\n" + "-" * 50)

    print(
        f"Image row: {row}"
    )

    print(
        "Time:",
        timestamp.strftime(
            "%Y-%m-%d %H:%M:%S.%f"
        )[:-3],
        "UTC"
    )

    print(
        f"Nadir latitude : "
        f"{lat[center]:.6f}°"
    )

    print(
        f"Nadir longitude: "
        f"{lon[center]:.6f}°"
    )


# ============================================================
# CENTRAL IMAGE ROW
# ============================================================

CENTER_ROW = IMAGE_HEIGHT // 2

timestamp, lat, lon = geolocate_row(
    CENTER_ROW
)

CENTER_COLUMN = IMAGE_WIDTH // 2


print("\n")
print("=" * 70)
print("CENTRAL IMAGE POINT")
print("=" * 70)

print(
    "Image row:",
    CENTER_ROW
)

print(
    "Image column:",
    CENTER_COLUMN
)

print(
    "Time:",
    timestamp.strftime(
        "%Y-%m-%d %H:%M:%S.%f"
    )[:-3],
    "UTC"
)

print(
    f"Latitude : "
    f"{lat[CENTER_COLUMN]:.6f}°"
)

print(
    f"Longitude: "
    f"{lon[CENTER_COLUMN]:.6f}°"
)

print(
    f"Coordinates: "
    f"{lat[CENTER_COLUMN]:.6f}°, "
    f"{lon[CENTER_COLUMN]:.6f}°"
)

print("=" * 70)