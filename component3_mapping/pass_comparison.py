"""Render a paired geographic crop with identical sampling and coastline linework."""

import json
from pathlib import Path

import numpy as np
from PIL import Image
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.collections import LineCollection
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, MaxNLocator

from .pass_map import COASTLINE


def _mercator(latitude):
    latitude = np.clip(latitude, -85.05112878, 85.05112878)
    return np.degrees(np.arcsinh(np.tan(np.radians(latitude))))


def _extent(record, reference):
    b = record["bounds"]
    shift = 360 * round((reference - (b["west"] + b["east"]) / 2) / 360)
    return b["west"] + shift, b["east"] + shift, _mercator(b["south"]), _mercator(b["north"])


def _lines(box):
    west, east, south, north = box
    center = (west + east) / 2
    features = json.loads(COASTLINE.read_text(encoding="utf-8"))["features"]
    lines = []
    for feature in features:
        geo = feature["geometry"]
        parts = [geo["coordinates"]] if geo["type"] == "LineString" else geo["coordinates"]
        for part in parts:
            points = np.array(part)
            x = np.degrees(np.unwrap(np.radians(points[:, 0])))
            x += 360 * round((center - x.mean()) / 360)
            y = _mercator(points[:, 1])
            if y.min() > north or y.max() < south:
                continue
            for offset in (-360, 0, 360):
                if x.min() + offset <= east and x.max() + offset >= west:
                    lines.append(np.column_stack((x + offset, y)))
    return lines


def _read_rgba(path):
    with Image.open(path) as image:
        return np.asarray(image.convert("RGBA"))


def _on_swath(points, rgba, extent):
    """Identify reference vertices that are on visible imagery in each panel."""
    w, e, s, n = extent
    x, y = points.T
    h, width = rgba.shape[:2]
    ix = np.clip(((x-w)/(e-w)*width).astype(int), 0, width-1)
    iy = np.clip(((n-y)/(n-s)*h).astype(int), 0, h-1)
    return (x >= w) & (x <= e) & (y >= s) & (y <= n) & (rgba[iy, ix, 3] > 127)


def write_comparison(before_record, before_path, after_record, after_path, out_path, *,
                     target_location=(71.5, 21.0), after_title="After · refinement decision"):
    """Compare the same pass on the same Web Mercator axes, saving a PNG."""
    if before_record["start_time_utc"] != after_record["start_time_utc"]:
        raise ValueError("Comparison requires the same pass start time.")
    reference = (before_record["bounds"]["west"] + before_record["bounds"]["east"]) / 2
    extents = [_extent(r, reference) for r in (before_record, after_record)]
    images = [_read_rgba(p) for p in (before_path, after_path)]
    common = (max(e[0] for e in extents), min(e[1] for e in extents),
              max(e[2] for e in extents), min(e[3] for e in extents))
    west, east, south, north = common
    if west >= east or south >= north:
        raise ValueError("Before and after footprints have no shared bounding box.")
    lines = _lines(common)
    requested_lon, requested_lat = target_location
    target_lon = requested_lon + 360 * round((reference - requested_lon) / 360)
    target = np.array([target_lon, _mercator(requested_lat)])
    center = np.array([(west+east)/2, (south+north)/2])
    if lines:
        pts = np.vstack(lines)
        visible = _on_swath(pts, images[0], extents[0]) & _on_swath(pts, images[1], extents[1])
        if visible.any():
            candidates = pts[visible]
            if not (west <= target[0] <= east and south <= target[1] <= north):
                target = center
            center = candidates[np.argmin(np.sum((candidates-target)**2, axis=1))]
    # Identical 4° projected window (or maximum available for smaller swaths).
    radius = min(2.0, (east-west)/2, (north-south)/2)
    x = np.clip(center[0],west+radius,east-radius)
    y = np.clip(center[1],south+radius,north-radius)
    window = (x-radius,x+radius,y-radius,y+radius)
    fig = Figure(figsize=(11.2,6.2),dpi=150,facecolor="#f8fafc")
    FigureCanvasAgg(fig)
    axes = fig.subplots(1, 2)
    fig.subplots_adjust(left=.065,right=.985,top=.82,bottom=.12,wspace=.14)
    stamp = str(before_record["start_time_utc"]).replace("T"," ").replace("+00:00"," UTC")
    fig.text(.065,.953,"NOAA-19 coastline alignment",fontsize=18,color="#152a3b",weight="bold")
    fig.text(.065,.91,stamp+"     |     Natural Earth 1:50m coastline shown in cyan",fontsize=10,color="#354757")
    for ax, rgba, extent, title in zip(axes, images, extents,
                                      ("Before · TLE + sensor geometry",after_title)):
        ax.set_facecolor("#2e3742")
        ax.imshow(rgba,origin="upper",extent=extent,interpolation="bilinear",aspect="equal")
        ax.add_collection(LineCollection(lines,colors="#20efff",linewidths=.75,alpha=.9))
        ax.set(xlim=window[:2],ylim=window[2:])
        ax.set_title(title,loc="left",fontsize=12,pad=9)
        ax.xaxis.set_major_locator(MaxNLocator(4))
        ax.yaxis.set_major_locator(MaxNLocator(4))
        ax.xaxis.set_major_formatter(FuncFormatter(lambda v,i:f"{(v+180)%360-180:g}°"))
        ax.yaxis.set_major_formatter(FuncFormatter(
            lambda v,i:f"{np.degrees(np.arctan(np.sinh(np.radians(v)))):.1f}°"))
        ax.tick_params(axis="both",labelsize=8,colors="#3a4852")
    fig.text(.065,.034,"Identical Web Mercator extent in both panels. Shaded margins indicate no swath data.",
             fontsize=9,color="#354757")
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True,exist_ok=True)
    fig.savefig(out_path,format="png")
    return out_path
