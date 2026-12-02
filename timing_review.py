"""Independent timing-sensitivity experiment. Does not configure live navigation."""
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from scipy.spatial import cKDTree

import image_map_app as app
from component3_mapping.coast_refinement import _coast_samples, _edges, _xyz
from component3_mapping.pass_comparison import write_comparison
from component3_mapping.pass_geometry import generate, prepare_sample_geometry
from component3_mapping.pass_map import write_map


def main():
    base = app.OUTPUT_ROOT / "geometry"
    output = app.OUTPUT_ROOT / "timing_review"
    output.mkdir(exist_ok=True)
    entries = {entry["id"]: entry for entry in app.discover_passes()}
    preview, report = [], []
    for record in json.loads((base / "passes.json").read_text(encoding="utf8")):
        entry = entries[record["id"]]
        tle = app.ClosestEpochTLESelector().select_from_file(app.TLE_PATH, entry["start_time"])
        original = base / Path(record["overlay_url"]).name
        with Image.open(original) as im:
            alpha = np.array(im.getchannel("A"))
        with Image.open(entry["image_path"]) as im:
            rgb = np.array(im.convert("RGB"))
        first, last = record["georeference"]["active_columns"]
        if record["georeference"]["rotated_180"]:
            first, last = rgb.shape[1]-1-last, rgb.shape[1]-1-first
        rows, cols, _ = _edges(rgb, first, last)
        stride = max(1, len(rows)//14000)
        locate = prepare_sample_geometry(entry, tle, rows[::stride], cols[::stride], time_margin_s=100)
        lat, lon = _coast_samples(record, cv2.erode(alpha, np.ones((35,35), "uint8"))).T
        reference = _xyz(lat, lon)
        blocks = (np.floor(lat/4)+2*np.floor(lon/4)).astype(int) % 4
        if any(np.count_nonzero(blocks == k) < 10 for k in range(4)) or len(rows) < 50:
            print(entry["name"], "Insufficient evidence for timing review")
            continue
        offsets = np.arange(-100, 101, 2)
        scores = []
        for offset in offsets:
            tree = cKDTree(_xyz(*locate(offset, 0, 1, 0)))
            distances = np.minimum(tree.query(reference)[0], 90)
            scores.append([distances[blocks == k].mean() for k in range(4)])
        scores = np.array(scores)
        best = int(offsets[scores.mean(axis=1).argmin()])
        zero = scores[offsets == 0][0]
        held_out = []
        for k in range(4):
            fit_index = scores[:, np.arange(4) != k].mean(axis=1).argmin()
            held_out.append(float(scores[fit_index, k]))
        date = entry["start_time"].date().isoformat()
        out = output / (date + ".png")
        candidate = generate(entry, tle, out, time_offset_s=best)
        candidate["overlay_path"] = str(out)
        preview.append(candidate)
        write_comparison(record, original, candidate, out, output / (date + "_comparison.png"),
                         target_location=(51.3, 25.3), after_title=f"Timing hypothesis · {best:+d} seconds")
        summary = dict(date=date, extracted_utc=record["start_time_utc"], trial_offset_s=best,
                       block_optima_s=offsets[scores.argmin(axis=0)].tolist(),
                       baseline_block_km=zero.tolist(), held_out_block_km=held_out)
        report.append(summary)
        print(date, best, round(zero.mean(), 2), round(np.mean(held_out), 2), flush=True)
    html = write_map(preview, output / "map.html")
    html.write_text(html.read_text(encoding="utf8").replace("NOAA-19 pass map", "NOAA-19 timing diagnostic").replace(
        "Web Mercator ·", "Trial placements only. Labels show the original extracted UTC. Web Mercator ·"), encoding="utf8")
    (output / "diagnostics.json").write_text(json.dumps(report, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
