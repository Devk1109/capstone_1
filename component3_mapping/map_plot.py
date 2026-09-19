import matplotlib.pyplot as plt


def plot_scan(
        latitudes,
        longitudes,
        output_path="scan_footprint.png"
    ):

    plt.figure(figsize=(12, 6))

    plt.plot(
        longitudes,
        latitudes,
        linewidth=2
    )

    plt.xlabel("Longitude (degrees)")
    plt.ylabel("Latitude (degrees)")

    plt.title(
        "NOAA-19 AVHRR Scan Footprint"
    )

    plt.grid(True)

    plt.savefig(
        output_path,
        dpi=300,
        bbox_inches="tight"
    )

    plt.show()

import cartopy.crs as ccrs
import cartopy.feature as cfeature


def plot_scan_on_map(
        latitudes,
        longitudes,
        output_path="noaa19_scan_map.png"
    ):

    fig = plt.figure(figsize=(14, 7))

    ax = plt.axes(
        projection=ccrs.PlateCarree()
    )

    ax.set_global()

    ax.add_feature(
        cfeature.LAND
    )

    ax.add_feature(
        cfeature.OCEAN
    )

    ax.add_feature(
        cfeature.COASTLINE
    )

    ax.add_feature(
        cfeature.BORDERS,
        linestyle=":"
    )

    ax.gridlines(
        draw_labels=True
    )

    ax.plot(
        longitudes,
        latitudes,
        linewidth=2,
        transform=ccrs.PlateCarree()
    )

    ax.set_title(
        "NOAA-19 AVHRR Scan Footprint"
    )

    plt.savefig(
        output_path,
        dpi=300,
        bbox_inches="tight"
    )

    plt.show()