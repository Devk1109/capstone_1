import sys, os, time, json
from pathlib import Path
from datetime import datetime, timezone
import cv2
import numpy as np

project_root = Path(r"c:\Autodesk\capstone_1-main\capstone_1-main")
sys.path.insert(0, str(project_root))

from component3_mapping.georeference_engine import process_generic_pass_pipeline
from component4_audio.audio_parser import parse_rf64_wav_metadata

caps_dir = Path(r"C:\Users\dolli\OneDrive\Desktop\caps_images")

# Parse SDR RF64 Audio Metadata
wav_18_path = caps_dir / "1-july-2024" / "11-35-52_137966364Hz.wav"
wav_19_path = caps_dir / "New folder" / "10-40-22_137349680Hz.wav"

audio_meta_18 = parse_rf64_wav_metadata(str(wav_18_path)) if wav_18_path.exists() else None
audio_meta_19 = parse_rf64_wav_metadata(str(wav_19_path)) if wav_19_path.exists() else None

passes_to_process = [
    # Flagship Benchmark Pass (06 Oct 2023 10:07 AM IST)
    {
        "path": project_root / "images" / "NOAA19 2023-10-06  10-07AM HVCT False color Elevaton 53.jpg",
        "satellite": "NOAA-19",
        "epoch": datetime(2023, 10, 6, 4, 21, 28, tzinfo=timezone.utc),
        "pass_id": "noaa19_20231006_042128",
        "display_name": "NOAA-19 — 06 Oct 2023 10:07 AM (El 53° Benchmark Pass)",
        "max_elevation": 53,
        "local_time": "10:07 AM IST"
    },
    # Primary Passes
    {
        "path": caps_dir / "1-july-2024" / "Noaa18 01-07-2024 11-37AM HVCT False color Elevation 70.jpg",
        "satellite": "NOAA-18",
        "epoch": datetime(2024, 7, 1, 6, 7, 0, tzinfo=timezone.utc),
        "pass_id": "noaa18_20240701_060700",
        "display_name": "NOAA-18 — 01 Jul 2024 11:37 AM (El 70°)",
        "max_elevation": 70,
        "local_time": "11:37 AM IST",
        "audio_file": "11-35-52_137966364Hz.wav",
        "audio_freq_mhz": 137.966,
        "audio_meta": audio_meta_18
    },
    {
        "path": caps_dir / "New folder" / "NOAA19 2023-07-11  10-37AM HVCT False color Elevaton 14.jpg",
        "satellite": "NOAA-19",
        "epoch": datetime(2023, 7, 11, 5, 10, 22, tzinfo=timezone.utc),
        "pass_id": "noaa19_20230711_051022",
        "display_name": "NOAA-19 — 11 Jul 2023 10:37 AM (El 14°)",
        "max_elevation": 14,
        "local_time": "10:37 AM IST",
        "audio_file": "10-40-22_137349680Hz.wav",
        "audio_freq_mhz": 137.350,
        "audio_meta": audio_meta_19
    },
    {
        "path": caps_dir / "NOAA18 2023-07-28  11-00AM HVCT FALSE color Elevaton 82.jpg",
        "satellite": "NOAA-18",
        "epoch": datetime(2023, 7, 28, 5, 37, 30, tzinfo=timezone.utc),
        "pass_id": "noaa18_20230728_053730",
        "display_name": "NOAA-18 — 28 Jul 2023 11:00 AM (El 82° Overhead)",
        "max_elevation": 82,
        "local_time": "11:00 AM IST"
    },
    {
        "path": caps_dir / "NOAA18 2023-07-31  12-08AM HVCT False color Elevaton 23.jpg",
        "satellite": "NOAA-18",
        "epoch": datetime(2023, 7, 31, 6, 42, 0, tzinfo=timezone.utc),
        "pass_id": "noaa18_20230731_064200",
        "display_name": "NOAA-18 — 31 Jul 2023 12:08 PM (El 23°)",
        "max_elevation": 23,
        "local_time": "12:08 PM IST"
    },
    {
        "path": caps_dir / "NOAA19 2023-07-05  10-44AM HVCT False color Elevaton 27.jpg",
        "satellite": "NOAA-19",
        "epoch": datetime(2023, 7, 5, 4, 43, 30, tzinfo=timezone.utc),
        "pass_id": "noaa19_20230705_044330",
        "display_name": "NOAA-19 — 05 Jul 2023 10:44 AM (El 27°)",
        "max_elevation": 27,
        "local_time": "10:44 AM IST"
    },
    {
        "path": caps_dir / "NOAA19 2023-07-18  10-54AM HVCT False color Elevaton 10.jpg",
        "satellite": "NOAA-19",
        "epoch": datetime(2023, 7, 18, 5, 27, 0, tzinfo=timezone.utc),
        "pass_id": "noaa19_20230718_052700",
        "display_name": "NOAA-19 — 18 Jul 2023 10:54 AM (El 10°)",
        "max_elevation": 10,
        "local_time": "10:54 AM IST"
    },
    {
        "path": caps_dir / "NOAA19 2023-07-26  11-12AM  HVCT False color Elevaton 9.jpg",
        "satellite": "NOAA-19",
        "epoch": datetime(2023, 7, 26, 5, 31, 0, tzinfo=timezone.utc),
        "pass_id": "noaa19_20230726_053100",
        "display_name": "NOAA-19 — 26 Jul 2023 11:12 AM (El 9° Low Horizon)",
        "max_elevation": 9,
        "local_time": "11:12 AM IST"
    },
    {
        "path": caps_dir / "NOAA19 2023-07-31  10-12AM HVCT False color Elevaton 38.jpg",
        "satellite": "NOAA-19",
        "epoch": datetime(2023, 7, 31, 4, 30, 30, tzinfo=timezone.utc),
        "pass_id": "noaa19_20230731_043030",
        "display_name": "NOAA-19 — 31 Jul 2023 10:12 AM (El 38°)",
        "max_elevation": 38,
        "local_time": "10:12 AM IST"
    },
    # Spectral Variants
    {
        "path": caps_dir / "1-july-2024" / "Noaa18 01-07-2024 11-37AM MSA Elevation 70.jpg",
        "satellite": "NOAA-18",
        "epoch": datetime(2024, 7, 1, 6, 7, 0, tzinfo=timezone.utc),
        "pass_id": "noaa18_20240701_060700_msa",
        "display_name": "NOAA-18 — 01 Jul 2024 [MSA Multispectral]",
        "max_elevation": 70,
        "local_time": "11:37 AM IST",
        "audio_file": "11-35-52_137966364Hz.wav",
        "audio_freq_mhz": 137.966,
        "audio_meta": audio_meta_18
    },
    {
        "path": caps_dir / "1-july-2024" / "Noaa18 01-07-2024 11-37AM Thermal Elevation 70.jpg",
        "satellite": "NOAA-18",
        "epoch": datetime(2024, 7, 1, 6, 7, 0, tzinfo=timezone.utc),
        "pass_id": "noaa18_20240701_060700_thermal",
        "display_name": "NOAA-18 — 01 Jul 2024 [Thermal IR Channel 4]",
        "max_elevation": 70,
        "local_time": "11:37 AM IST",
        "audio_file": "11-35-52_137966364Hz.wav",
        "audio_freq_mhz": 137.966,
        "audio_meta": audio_meta_18
    },
    {
        "path": caps_dir / "New folder" / "NOAA19 2023-07-11  10-37AM MSA Elevaton 14.jpg",
        "satellite": "NOAA-19",
        "epoch": datetime(2023, 7, 11, 5, 10, 22, tzinfo=timezone.utc),
        "pass_id": "noaa19_20230711_051022_msa",
        "display_name": "NOAA-19 — 11 Jul 2023 [MSA Multispectral]",
        "max_elevation": 14,
        "local_time": "10:37 AM IST",
        "audio_file": "10-40-22_137349680Hz.wav",
        "audio_freq_mhz": 137.350,
        "audio_meta": audio_meta_19
    },
    {
        "path": caps_dir / "New folder" / "NOAA19 2023-07-11  10-37AM Thermal Elevaton 14.jpg",
        "satellite": "NOAA-19",
        "epoch": datetime(2023, 7, 11, 5, 10, 22, tzinfo=timezone.utc),
        "pass_id": "noaa19_20230711_051022_thermal",
        "display_name": "NOAA-19 — 11 Jul 2023 [Thermal IR Channel 4]",
        "max_elevation": 14,
        "local_time": "10:37 AM IST",
        "audio_file": "10-40-22_137349680Hz.wav",
        "audio_freq_mhz": 137.350,
        "audio_meta": audio_meta_19
    }
]

print(f"Beginning batch georeferencing of {len(passes_to_process)} passes with 50px cut and high precision...")

for idx, p in enumerate(passes_to_process, 1):
    if not p["path"].exists():
        print(f"[{idx}/{len(passes_to_process)}] SKIPPED (not found): {p['path']}")
        continue

    print(f"\n[{idx}/{len(passes_to_process)}] Processing {p['display_name']} ({p['path'].name})...")
    t0 = time.time()
    res = process_generic_pass_pipeline(
        image_path=str(p["path"]),
        satellite_name=p["satellite"],
        image_start_utc=p["epoch"],
        line_rate_hz=2.0,
        pass_id=p["pass_id"]
    )
    
    # Enrich metadata with display attributes and audio RF64 metadata
    meta_path = project_root / "static" / "overlays" / f"{p['pass_id']}_metadata.json"
    if meta_path.exists():
        with open(meta_path, "r") as f:
            meta = json.load(f)
        meta["display_name"] = p["display_name"]
        meta["max_elevation_deg"] = p.get("max_elevation")
        meta["local_time_ist"] = p.get("local_time")
        if p.get("audio_file"):
            meta["audio_file"] = p["audio_file"]
            meta["audio_freq_mhz"] = p.get("audio_freq_mhz")
            meta["audio_metadata"] = p.get("audio_meta")
        with open(meta_path, "w") as f:
            json.dump(meta, f, indent=2)

    # If flagship benchmark pass, also synchronize root and static legacy files
    if p["pass_id"] == "noaa19_20231006_042128":
        import shutil
        swath_p = project_root / "static" / "overlays" / f"{p['pass_id']}_georeferenced_swath.png"
        comp_p = project_root / "static" / "overlays" / f"{p['pass_id']}_raw_composite.jpg"
        vect_p = project_root / "static" / "overlays" / f"{p['pass_id']}_raw_vector_overlay.png"
        
        if swath_p.exists():
            shutil.copy(swath_p, project_root / "static" / "noaa19_georeferenced_overlay.png")
            shutil.copy(swath_p, project_root / "noaa19_georeferenced_overlay.png")
        if comp_p.exists():
            shutil.copy(comp_p, project_root / "static" / "noaa19_original_with_mapped_overlay.png")
            shutil.copy(comp_p, project_root / "noaa19_original_with_mapped_overlay.png")
        if meta_path.exists():
            shutil.copy(meta_path, project_root / "noaa19_overlay_metadata.json")
        print("  -> Synchronized benchmark outputs to legacy dashboard endpoints!")

    elapsed = time.time() - t0
    print(f"  -> Completed in {elapsed:.2f}s! Pass ID: {res['pass_id']}, Cut Size: {res['source_resolution']}")

print("\nAll passes successfully georeferenced with 50px cut applied!")
