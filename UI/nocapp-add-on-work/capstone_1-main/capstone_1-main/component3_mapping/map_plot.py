"""
map_plot.py
===========
Geographic visualization of satellite scan footprints, coordinate pairs,
and orthorectified image overlays using standard Matplotlib.
"""

import json
import os
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image


def plot_georeferenced_overlay_map(
    overlay_png_path: str,
    metadata_json_path: str,
    output_plot_path: str = "noaa19_georeferenced_map.png"
):
    """
    Render a high-precision geographic map plot showing:
    1. The reprojected satellite pass imagery
    2. Geographic parallels and meridians (lat/lon grid)
    3. The 6 coordinate pairs (sub-satellite point, 4 corners, and Footprint Center)
    4. Highlighted Footprint Center anchor
    """
    if not os.path.exists(overlay_png_path) or not os.path.exists(metadata_json_path):
        print(f"Overlay or metadata missing: {overlay_png_path}, {metadata_json_path}")
        return

    with open(metadata_json_path, "r") as f:
        meta = json.load(f)

    bounds = meta["bounds"]
    south = bounds["south"]
    north = bounds["north"]
    west = bounds["west"]
    east = bounds["east"]

    pairs = meta["six_coordinate_pairs"]
    p1 = pairs["pair_1_sub_satellite"]
    p2 = pairs["pair_2_footprint_center"]
    p3 = pairs["pair_3_top_left"]
    p4 = pairs["pair_4_top_right"]
    p5 = pairs["pair_5_bottom_left"]
    p6 = pairs["pair_6_bottom_right"]

    img = Image.open(overlay_png_path)
    img_arr = np.array(img)

    fig, ax = plt.subplots(figsize=(13, 11), dpi=200)

    # Plot background dark/navy canvas
    ax.set_facecolor("#0b132b")

    # Display image overlay with exact extent [west, east, south, north]
    ax.imshow(img_arr, extent=[west, east, south, north], aspect="auto", origin="upper", zorder=2)

    # Plot swath boundary polygon
    swath_lons = [p3["longitude"], p4["longitude"], p6["longitude"], p5["longitude"], p3["longitude"]]
    swath_lats = [p3["latitude"], p4["latitude"], p6["latitude"], p5["latitude"], p3["latitude"]]
    ax.plot(swath_lons, swath_lats, color="#00f5d4", linestyle="--", linewidth=1.8, label="Swath Boundary (AVHRR +/-55.37°)", zorder=3)

    # Plot corner points (Pairs 3, 4, 5, 6)
    corner_lons = [p3["longitude"], p4["longitude"], p5["longitude"], p6["longitude"]]
    corner_lats = [p3["latitude"], p4["latitude"], p5["latitude"], p6["latitude"]]
    ax.scatter(corner_lons, corner_lats, color="#ff0054", s=90, marker="s", edgecolors="white", linewidth=1.5, zorder=5, label="Swath Corners (Pairs 3, 4, 5, 6)")

    # Plot Pair 1: Sub-satellite point
    ax.scatter([p1["longitude"]], [p1["latitude"]], color="#70d6ff", s=130, marker="^", edgecolors="black", linewidth=1.5, zorder=6, label=f"Pair 1: Sub-Satellite Point ({p1['latitude']:.2f}°, {p1['longitude']:.2f}°)")

    # Plot Pair 2: Footprint Center (BEST ESTIMATE)
    ax.scatter([p2["longitude"]], [p2["latitude"]], color="#ffd166", s=220, marker="o", edgecolors="#d90429", linewidth=2.5, zorder=7, label=f"Pair 2: Footprint Center ({p2['latitude']:.2f}°, {p2['longitude']:.2f}°) [BEST]")

    # Precision target reticle around Footprint Center
    ax.axvline(x=p2["longitude"], color="#ffd166", linestyle=":", linewidth=1.2, alpha=0.7, zorder=4)
    ax.axhline(y=p2["latitude"], color="#ffd166", linestyle=":", linewidth=1.2, alpha=0.7, zorder=4)

    # Annotations
    ax.annotate(
        f"Pair 2: Footprint Center (BEST)\nLat: {p2['latitude']:.4f}° N\nLon: {p2['longitude']:.4f}° E\nAnchors Pixel ({p2['pixel_row']}, {p2['pixel_col']})",
        xy=(p2["longitude"], p2["latitude"]),
        xytext=(p2["longitude"] + 2.5, p2["latitude"] + 2.5),
        arrowprops=dict(facecolor="#ffd166", edgecolor="white", width=1.5, headwidth=8),
        color="#ffffff",
        fontsize=9,
        fontweight="bold",
        bbox=dict(boxstyle="round,pad=0.5", facecolor="#1c2541", edgecolor="#ffd166", alpha=0.9),
        zorder=8
    )

    ax.annotate(
        f"Pair 3 (Top-Left)\n{p3['latitude']:.2f}°, {p3['longitude']:.2f}°",
        xy=(p3["longitude"], p3["latitude"]),
        xytext=(p3["longitude"] - 5.5, p3["latitude"] + 0.5),
        color="#ff758f", fontsize=8, fontweight="bold", zorder=8
    )
    ax.annotate(
        f"Pair 4 (Top-Right)\n{p4['latitude']:.2f}°, {p4['longitude']:.2f}°",
        xy=(p4["longitude"], p4["latitude"]),
        xytext=(p4["longitude"] - 6.0, p4["latitude"] + 1.0),
        color="#ff758f", fontsize=8, fontweight="bold", zorder=8
    )
    ax.annotate(
        f"Pair 5 (Bottom-Left)\n{p5['latitude']:.2f}°, {p5['longitude']:.2f}°",
        xy=(p5["longitude"], p5["latitude"]),
        xytext=(p5["longitude"] - 1.0, p5["latitude"] - 2.5),
        color="#ff758f", fontsize=8, fontweight="bold", zorder=8
    )
    ax.annotate(
        f"Pair 6 (Bottom-Right)\n{p6['latitude']:.2f}°, {p6['longitude']:.2f}°",
        xy=(p6["longitude"], p6["latitude"]),
        xytext=(p6["longitude"] + 1.0, p6["latitude"] - 2.0),
        color="#ff758f", fontsize=8, fontweight="bold", zorder=8
    )

    # Gridlines and styling
    ax.grid(True, which="both", color="#3a506b", linestyle=":", linewidth=0.8, alpha=0.8, zorder=1)
    ax.set_xlim(west, east)
    ax.set_ylim(south, north)
    ax.set_xlabel("Longitude (Degrees East)", fontsize=11, fontweight="bold", color="#e0e1dd")
    ax.set_ylabel("Latitude (Degrees North)", fontsize=11, fontweight="bold", color="#e0e1dd")
    ax.tick_params(colors="#e0e1dd", labelsize=10)

    title_str = (
        "NOAA-19 AVHRR/3 Georeferenced Pass Overlay & Swath Geometry (WGS-84 Ellipsoid)\n"
        f"Pass Start: 2023-10-06 04:21:28 UTC | Anchor: Footprint Center ({p2['latitude']:.4f}° N, {p2['longitude']:.4f}° E)"
    )
    ax.set_title(title_str, fontsize=12, fontweight="bold", color="#ffffff", pad=14)

    legend = ax.legend(loc="upper right", facecolor="#1c2541", edgecolor="#00f5d4", fontsize=9, labelcolor="#ffffff")
    legend.set_zorder(9)

    plt.tight_layout()
    plt.savefig(output_plot_path, dpi=200, bbox_inches="tight", facecolor="#0b132b")
    plt.close()
    print(f"Generated verification plot: {output_plot_path}")