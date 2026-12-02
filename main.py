"""Console entry point for the single-image geolocation component."""

import argparse

from component4_application.image_geolocation import ImageGeolocationComponent


IMAGE_FILE = "images/NOAA19 2023-10-06  10-07AM HVCT False color Elevaton 53.jpg"
TLE_FILE = "tle/TLE_archive.txt"


def main(image_file: str = IMAGE_FILE, tle_file: str = TLE_FILE, orientation: str = "north-up") -> None:
    image_job = ImageGeolocationComponent(image_file, tle_file, orientation=orientation)
    result = image_job.process()

    print("=" * 70)
    print("NOAA-19 WXTOIMG GEOLOCATION")
    print("=" * 70)
    print("Image:", result.image_path)
    print("Image size:", result.image_width, "x", result.image_height)
    print("Image start:", result.image_start_time)
    print(f"Image line rate: {result.line_rate:g} lines/sec")
    print(
        "Approximate image duration:",
        f"{result.image_height / result.line_rate:.1f} seconds",
    )

    print("\nSelected TLE:")
    print(result.tle.line1)
    print(result.tle.line2)

    print("\nCalculating selected image rows...")
    for row_result in result.selected_rows:
        print("\n" + "-" * 50)
        print(f"Image row: {row_result.row}")
        print("Time:", row_result.timestamp.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3], "UTC")
        print(f"Center-column latitude : {row_result.latitude:.6f}°")
        print(f"Center-column longitude: {row_result.longitude:.6f}°")

    point = result.center_point
    print("\n")
    print("=" * 70)
    print("CENTRAL IMAGE POINT")
    print("=" * 70)
    print("Image row:", point.row)
    print("Image column:", point.column)
    print("Time:", point.timestamp.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3], "UTC")
    print(f"Latitude : {point.latitude:.6f}°")
    print(f"Longitude: {point.longitude:.6f}°")
    print(f"Coordinates: {point.latitude:.6f}°, {point.longitude:.6f}°")
    print("=" * 70)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Geolocate one NOAA satellite image.")
    parser.add_argument("image", nargs="?", default=IMAGE_FILE, help="Image path")
    parser.add_argument("--tle-file", default=TLE_FILE, help="TLE archive path")
    parser.add_argument("--orientation", choices=("north-up", "acquisition"), default="north-up")
    arguments = parser.parse_args()
    main(arguments.image, arguments.tle_file, arguments.orientation)
