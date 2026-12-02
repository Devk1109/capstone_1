"""Serve an interactive image map using this project's geolocation pipeline.

The UI stylesheet is borrowed from ``UI/nocapp-add-on-work``. No UI-folder
calculation code is imported: timestamps, TLE selection, and geolocation all
come from the active project components.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import uuid
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from PIL import Image

from component1_tle.tle_selector import ClosestEpochTLESelector, TLEFileReader, audit_archive
from component3_mapping.image_metadata import read_image_start_time


PROJECT_ROOT = Path(__file__).resolve().parent
IMAGE_ROOT = PROJECT_ROOT / "images"
TLE_PATH = PROJECT_ROOT / "tle" / "TLE_archive.txt"
UI_ROOT = PROJECT_ROOT / "image_map_ui"
OUTPUT_ROOT = PROJECT_ROOT / "mapped_overlays"

def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def scan_image_folder() -> tuple[list[dict], list[tuple[Path, str]]]:
    """Return map-ready images and an explanation for each rejected file."""
    entries = []
    skipped: list[tuple[Path, str]] = []
    seen_content: set[str] = set()
    supported_extensions = {".jpg", ".jpeg", ".png"}
    for path in sorted(IMAGE_ROOT.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix.lower() not in supported_extensions:
            skipped.append((path, f"unsupported file type {path.suffix or '(no extension)'}; expected JPG, JPEG, or PNG"))
            continue
        try:
            with Image.open(path) as image:
                size = image.size
                image.verify()
            if size[0] not in (909, 940, 1040):
                skipped.append((path, f"image width is {size[0]} px; supported WXtoImg layouts are 909, 940 and 1040 px"))
                continue
            start_time = read_image_start_time(path)
            content_hash = _sha256(path)
            if content_hash in seen_content:
                skipped.append((path, f"duplicate image content, capture UTC {start_time.isoformat()}"))
                continue
            seen_content.add(content_hash)
        except (OSError, ValueError) as error:
            skipped.append((path, f"image cannot be read or has no supported capture time: {error}"))
            continue

        relative = path.relative_to(PROJECT_ROOT).as_posix()
        safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "_", path.stem).strip("_").lower()
        pass_id = f"{safe_name}_{content_hash[:8]}"
        entries.append(
            {
                "id": pass_id,
                "name": path.stem,
                "image_path": path,
                "image_url": "/" + quote(relative, safe="/"),
                "start_time": start_time,
                "width": size[0],
                "height": size[1],
                "content_hash": content_hash,
            }
        )
    return sorted(entries, key=lambda item: item["start_time"], reverse=True), skipped


def discover_passes() -> list[dict]:
    """Find unique images that the project can pass to its geolocation engine."""
    entries, _ = scan_image_folder()
    return entries


def map_entry(entry: dict, mode: str, output_root: Path) -> dict:
    from component3_mapping.pass_geometry import generate

    if mode not in {"sensor", "pixel-anchor", "refined"}:
        raise ValueError(f"Unsupported georeference mode: {mode}")
    print(f"{entry['image_path']}  {entry['start_time'].isoformat()} UTC", flush=True)
    tle = ClosestEpochTLESelector().select_from_file(TLE_PATH, entry["start_time"])
    output_root.mkdir(parents=True, exist_ok=True)
    # Each invocation owns its outputs, including overlapping HTTP requests.
    path = output_root / f"{entry['id']}_{mode}_{uuid.uuid4().hex}.png"
    baseline = path if mode != "refined" else path.with_name(path.stem + "_baseline.png")
    record = generate(entry, tle, baseline)
    if mode == "refined":
        from component3_mapping.coast_refinement import refine
        from component3_mapping.pass_comparison import write_comparison

        original = record
        record, diagnostics = refine(entry, tle, original, baseline, path)
        log_path = path.with_suffix(".json")
        log_path.write_text(json.dumps(diagnostics, indent=2, allow_nan=False), encoding="utf-8")
        record["refinement"] = diagnostics
        record["iteration_log"] = log_path.name
        comparison = path.with_name(path.stem + "_comparison.png")
        write_comparison(original, baseline, record, path, comparison)
        record["comparison"] = comparison.name
    def overlay_url(file):
        try:
            relative = file.resolve().relative_to(PROJECT_ROOT)
        except ValueError:
            return file.name  # portable batch export outside the project
        return "/" + quote(relative.as_posix(), safe="/")

    if mode == "refined":
        record["baseline_url"] = overlay_url(baseline)
    record.update(id=entry["id"], name=entry["name"], image_url=entry["image_url"],
                  satellite="NOAA-19", overlay_url=overlay_url(path),
                  tle_age_seconds=(entry["start_time"] - tle.epoch).total_seconds())
    return record


def map_pass(pass_id: str, georeference_mode: str | None = None) -> dict:
    entry = next((p for p in discover_passes() if p["id"] == pass_id), None)
    if entry is None:
        raise KeyError(f"Unknown image pass {pass_id!r}")
    return map_entry(entry, georeference_mode or "sensor", OUTPUT_ROOT)


class ImageMapHandler(SimpleHTTPRequestHandler):
    """Small standard-library HTTP server for the map page and JSON endpoints."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(PROJECT_ROOT), **kwargs)

    def end_headers(self) -> None:
        if urlparse(self.path).path.startswith("/mapped_overlays/"):
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/":
            page = (UI_ROOT / "index.html").read_text(encoding="utf-8")
            page = page.replace('data-default-mode="sensor"', f'data-default-mode="{self.server.default_mode}"')
            page = page.encode("utf-8")
            self._send_bytes(page, "text/html; charset=utf-8")
            return
        if parsed.path == "/api/passes":
            try:
                records = TLEFileReader().read(TLE_PATH)
                passes = [
                    {
                        "id": item["id"],
                        "name": item["name"],
                        "image_url": item["image_url"],
                        "start_time_utc": item["start_time"].isoformat(),
                        "width": item["width"],
                        "height": item["height"],
                        "tle_records_available": len(records),
                    }
                    for item in discover_passes()
                ]
                self._send_json({"ok": True, "passes": passes})
            except Exception as error:
                self._send_json({"ok": False, "error": str(error)}, status=500)
            return
        if parsed.path == "/api/maps":
            mode = parse_qs(parsed.query).get("mode", [self.server.default_mode])[0]
            try:
                if mode not in {"sensor", "pixel-anchor", "refined"}:
                    raise ValueError(f"Unsupported georeference mode: {mode}")
                entries, rejected = scan_image_folder()
                mapped = []
                skipped = [{"name": path.name, "reason": reason} for path, reason in rejected]
                for entry in entries:
                    try:
                        mapped.append(map_entry(entry, mode, OUTPUT_ROOT))
                    except Exception as error:
                        skipped.append({"name": entry["name"], "reason": f"mapping failed: {error}"})
                self._send_json({"ok": True, "maps": mapped, "skipped": skipped, "timing": timing_diagnostic(mapped)})
            except ValueError as error:
                self._send_json({"ok": False, "error": str(error)}, status=400)
            except Exception as error:
                self._send_json({"ok": False, "error": str(error)}, status=500)
            return
        if parsed.path == "/api/map":
            pass_id = parse_qs(parsed.query).get("id", [""])[0]
            mode = parse_qs(parsed.query).get("mode", [self.server.default_mode])[0]
            try:
                self._send_json({"ok": True, "map": map_pass(pass_id, mode)})
            except KeyError as error:
                self._send_json({"ok": False, "error": str(error)}, status=404)
            except ValueError as error:
                self._send_json({"ok": False, "error": str(error)}, status=400)
            except Exception as error:
                self._send_json({"ok": False, "error": str(error)}, status=500)
            return
        super().do_GET()

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/api/visual-match":
            self._send_json({"ok": False, "error": "Unknown endpoint."}, status=404)
            return
        self._send_json({"ok": False, "error": "Use the bounded coastline refinement mode."}, status=410)

    def _send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self._send_bytes(body, "application/json; charset=utf-8", status)

    def _send_bytes(self, body: bytes, content_type: str, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def timing_diagnostic(records: list[dict]) -> dict:
    """Use independently fitted proposals; a flag calls for timing evidence."""
    proposals = [r["refinement"]["proposed"]["time_offset_s"] for r in records
                 if r.get("refinement", {}).get("proposed_holdout_km") is not None]
    # 2 s is four APT lines. Time and along-track displacement are correlated.
    flag = len(proposals) >= 3 and (min(proposals) >= 2 or max(proposals) <= -2)
    return {"fitted_offsets_seconds": proposals, "systematic_offset_flag": flag,
            "interpretation": ("Inspect first-line timing and orbital provenance before changing defaults."
                               if flag else "No consistent large same-sign fit detected."
                               if len(proposals) >= 3 else "Insufficient independent passes.")}


def run_batch(georeference_mode: str, output_root: Path = OUTPUT_ROOT) -> int:
    """Map every usable unique image and print reasons for skipped files."""
    entries, skipped = scan_image_folder()
    print("=" * 72)
    print("BATCH IMAGE MAPPING")
    print("=" * 72)
    print(f"Images folder: {IMAGE_ROOT}")
    print(f"Unique images ready for mapping: {len(entries)}")
    if skipped:
        print(f"Files excluded during scan: {len(skipped)}")
        for path, reason in skipped:
            print(f"SKIPPED: {path} :: {reason}")
    else:
        print("Files excluded during scan: 0")

    if not TLE_PATH.is_file():
        print(f"ERROR: TLE archive is missing: {TLE_PATH}")
        for entry in entries:
            print(f"SKIPPED: {entry['image_path']} :: required TLE archive is missing")
        return 1
    try:
        tle_records = TLEFileReader().read(TLE_PATH)
    except Exception as error:
        print(f"ERROR: TLE archive could not be read: {error}")
        for entry in entries:
            print(f"SKIPPED: {entry['image_path']} :: TLE archive could not be read")
        return 1
    for warning in audit_archive(tle_records):
        print(f"TLE audit: {warning}")
    if not tle_records:
        print("ERROR: TLE archive contains no usable records.")
        for entry in entries:
            print(f"SKIPPED: {entry['image_path']} :: no usable TLE records")
        return 1

    maps = []
    mapped = 0
    failed = 0
    for index, entry in enumerate(sorted(entries, key=lambda item: item["start_time"]), start=1):
        print(f"\n[{index}/{len(entries)}] Mapping {entry['name']}")
        try:
            result = map_entry(entry, georeference_mode, output_root)
            maps.append(result)
            output_path = output_root / Path(result["overlay_url"]).name
            center = result["center_point"]
            print(f"MAPPED: {entry['image_path']}")
            print(f"  Center: {center['latitude']:.6f}°, {center['longitude']:.6f}°")
            print(f"  TLE epoch: {result['tle_epoch_utc']}")
            print(f"  Overlay: {output_path}")
            mapped += 1
        except Exception as error:
            print(f"SKIPPED: {entry['image_path']} :: mapping failed: {error}")
            failed += 1

    print("\n" + "=" * 72)
    print(f"BATCH COMPLETE: {mapped} mapped, {len(skipped) + failed} skipped")
    print("=" * 72)
    if maps:
        from component3_mapping.pass_map import write_map
        write_map(maps, output_root / "map.html")
        if georeference_mode == "refined":
            timing = timing_diagnostic(maps)
            print(timing["interpretation"])
            (output_root / "timing.json").write_text(json.dumps(timing, indent=2), encoding="utf-8")
        (output_root / "passes.json").write_text(json.dumps(maps, indent=2), encoding="utf-8")
    return 0 if mapped and not failed else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Map NOAA images with the active project geolocation calculations.")
    parser.add_argument("--host", default="127.0.0.1", help="Address to serve on")
    parser.add_argument("--port", type=int, default=8000, help="HTTP port")
    parser.add_argument(
        "--batch",
        action="store_true",
        help="Map all usable unique images under images/ and print skip reasons",
    )
    parser.add_argument(
        "--georeference-mode",
        choices=("sensor", "pixel-anchor", "refined"),
        default="sensor",
        help="Use sensor geometry, its pixel-anchor compatibility alias, or bounded coastline refinement",
    )
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_ROOT, help="Batch output directory")
    arguments = parser.parse_args()

    if arguments.batch:
        raise SystemExit(run_batch(arguments.georeference_mode, arguments.output_dir))

    available_passes, skipped_files = scan_image_folder()
    if not available_passes:
        raise SystemExit("No images with embedded capture timestamps were found in images/.")
    print(f"Found {len(available_passes)} unique image(s) with embedded capture timestamps.")
    for path, reason in skipped_files:
        print(f"Skipping {path}: {reason}")
    print(f"Open http://{arguments.host}:{arguments.port} in a browser.")
    print("The page calculates a separate overlay for every dated image.")
    print(f"Georeference mode: {arguments.georeference_mode}")
    server = ThreadingHTTPServer((arguments.host, arguments.port), ImageMapHandler)
    server.default_mode = arguments.georeference_mode
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping image map server.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
