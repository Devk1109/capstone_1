"""
component4_audio/audio_parser.py
================================
High-Speed RF64 / RIFF Audio & Baseband I/Q Metadata Extraction Engine.
Directly parses standard WAV (< 4GB) and RF64 (> 4GB) baseband recordings from
SDR++, SDR#, SatDump, and WXtoImg without loading multi-gigabyte raw arrays into RAM.
Extracts center frequency, sample rate, start/end timestamps, duration, and
automatically links recordings to decoded satellite passes.
"""

from datetime import datetime, timezone, timedelta
import os
from pathlib import Path
import re
import struct
from typing import Dict, Any, Optional, List


SATELLITE_FREQ_BANDS = [
    (137.050e6, 137.150e6, "NOAA-19"),
    (137.300e6, 137.400e6, "NOAA-19"),  # Common SDR++ center for NOAA-19
    (137.550e6, 137.680e6, "NOAA-15"),
    (137.850e6, 137.950e6, "NOAA-18"),
    (137.950e6, 138.050e6, "NOAA-18"),  # Common SDR++ center for NOAA-18
    (137.000e6, 138.000e6, "NOAA-19"),  # Generic APT band fallback
]


def identify_satellite_from_frequency(freq_hz: float) -> str:
    """Identify NOAA satellite platform from SDR center frequency."""
    if freq_hz <= 0:
        return "NOAA-19"
    for low, high, sat in SATELLITE_FREQ_BANDS:
        if low <= freq_hz <= high:
            return sat
    # Fallback heuristic
    if abs(freq_hz - 137.9125e6) < abs(freq_hz - 137.100e6):
        return "NOAA-18"
    return "NOAA-19"


def parse_rf64_wav_metadata(wav_path: str) -> Dict[str, Any]:
    """
    Parse RIFF / RF64 WAV header and extract format, rate, duration, and timestamps.
    Reads only the first few kilobytes so it executes in < 5 milliseconds even on 10+ GB files.
    """
    p = Path(wav_path).resolve()
    if not p.exists():
        raise FileNotFoundError(f"WAV audio file not found: {wav_path}")

    file_size = p.stat().st_size
    mtime = datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc)

    with open(p, "rb") as f:
        header = f.read(4096)

    if len(header) < 12:
        raise ValueError(f"File {wav_path} is too small to be a valid WAV file.")

    magic = header[:4]
    is_rf64 = (magic == b"RF64")
    is_riff = (magic == b"RIFF")

    if not (is_rf64 or is_riff):
        raise ValueError(f"Unsupported file format (Magic {magic}). Expected 'RIFF' or 'RF64'.")

    # Default values
    riff_size = file_size - 8
    data_size = file_size - 44
    sample_count = None
    channels = 2
    sample_rate = 2400000
    bits_per_sample = 16
    audio_format = 1

    offset = 12
    while offset < min(len(header), 2048):
        chunk_id = header[offset:offset+4]
        if len(chunk_id) < 4:
            break
        chunk_size = struct.unpack("<I", header[offset+4:offset+8])[0]
        chunk_data = header[offset+8:offset+8+chunk_size]

        if chunk_id == b"ds64" and len(chunk_data) >= 24:
            r_sz, d_sz, s_cnt = struct.unpack("<QQQ", chunk_data[:24])
            riff_size = r_sz
            data_size = d_sz
            sample_count = s_cnt
            offset += 8 + chunk_size
        elif chunk_id == b"fmt " and len(chunk_data) >= 16:
            audio_format, channels, sample_rate, byte_rate, block_align, bits_per_sample = struct.unpack(
                "<HHIIHH", chunk_data[:16]
            )
            offset += 8 + chunk_size
        elif chunk_id == b"data":
            if not is_rf64:
                data_size = chunk_size
            offset += 8
            break
        else:
            offset += 8 + chunk_size

    bytes_per_sample = (bits_per_sample // 8) * channels
    if bytes_per_sample > 0:
        calculated_samples = data_size // bytes_per_sample
        if not sample_count or sample_count == 0:
            sample_count = calculated_samples

    duration_seconds = sample_count / float(sample_rate) if sample_rate > 0 else 0.0

    # Extract Frequency from filename (e.g. 137349680Hz or 137.9125MHz)
    fname = p.name
    freq_match = re.search(r'(\d{8,9})Hz', fname, re.IGNORECASE)
    if freq_match:
        freq_hz = float(freq_match.group(1))
    else:
        freq_mhz_match = re.search(r'(\d{3}(?:\.\d+)?)\s*MHz', fname, re.IGNORECASE)
        if freq_mhz_match:
            freq_hz = float(freq_mhz_match.group(1)) * 1e6
        else:
            freq_hz = 137.100e6

    satellite = identify_satellite_from_frequency(freq_hz)

    # Extract Timestamp from filename (e.g. 10-40-22 or 11-35-52)
    time_match = re.search(r'(\d{2})[-_:](\d{2})[-_:](\d{2})', fname)
    if time_match:
        h, m, s = int(time_match.group(1)), int(time_match.group(2)), int(time_match.group(3))
        # Derive date from sibling image filenames, path, or file modification date
        year, month, day = None, None, None
        
        # 1. Check parent folder or path for YYYY-MM-DD
        d_match = re.search(r'\b(20\d{2})[-_](\d{1,2})[-_](\d{1,2})\b', str(p))
        if d_match:
            y, mo, d = int(d_match.group(1)), int(d_match.group(2)), int(d_match.group(3))
            if 1 <= mo <= 12 and 1 <= d <= 31:
                year, month, day = y, mo, d

        # 2. Check sibling images in the folder
        if not year:
            for f in p.parent.glob("*.jpg"):
                im_match = re.search(r'\b(20\d{2})[-_](\d{1,2})[-_](\d{1,2})\b', f.name)
                if im_match:
                    y, mo, d = int(im_match.group(1)), int(im_match.group(2)), int(im_match.group(3))
                    if 1 <= mo <= 12 and 1 <= d <= 31:
                        year, month, day = y, mo, d
                        break
                # Also check DD-MM-YYYY format (e.g. 01-07-2024)
                im_match_eu = re.search(r'\b(\d{1,2})[-_](\d{1,2})[-_](20\d{2})\b', f.name)
                if im_match_eu:
                    d, mo, y = int(im_match_eu.group(1)), int(im_match_eu.group(2)), int(im_match_eu.group(3))
                    if 1 <= mo <= 12 and 1 <= d <= 31:
                        year, month, day = y, mo, d
                        break

        # 3. Fallback to file modification time
        if not year:
            year, month, day = mtime.year, mtime.month, mtime.day

        # Check if local IST (files recorded in India: IST = UTC + 5:30)
        # Convert local HH:MM:SS to UTC
        total_sec = h * 3600 + m * 60 + s - int(5.5 * 3600)
        if total_sec < 0:
            total_sec += 86400
            day_offset = -1
        else:
            day_offset = 0
        
        utc_h = total_sec // 3600
        utc_m = (total_sec % 3600) // 60
        utc_s = total_sec % 60
        start_utc = datetime(year, month, day, utc_h, utc_m, utc_s, tzinfo=timezone.utc) + timedelta(days=day_offset)
    else:
        # Fallback to file creation time minus duration
        start_utc = mtime - timedelta(seconds=duration_seconds)

    end_utc = start_utc + timedelta(seconds=duration_seconds)

    # Discover sibling decoded images in the same folder
    parent_dir = p.parent
    sibling_images = []
    for ext in ("*.jpg", "*.jpeg", "*.png"):
        for img_p in parent_dir.glob(ext):
            sibling_images.append({
                "filename": img_p.name,
                "path": str(img_p),
                "size_bytes": img_p.stat().st_size
            })

    # Sort so False color / primary enhancements come first
    sibling_images.sort(key=lambda x: (
        0 if "HVCT" in x["filename"] or "False color" in x["filename"] else (
            1 if "MSA" in x["filename"] else (
                2 if "Thermal" in x["filename"] else 3
            )
        )
    ))

    return {
        "ok": True,
        "file_name": p.name,
        "file_path": str(p),
        "file_size_bytes": file_size,
        "file_size_gb": round(file_size / (1024**3), 3),
        "container_format": "RF64 (64-bit)" if is_rf64 else "RIFF WAV (32-bit)",
        "sample_rate_hz": sample_rate,
        "sample_rate_msps": round(sample_rate / 1e6, 3),
        "channels": channels,
        "channel_type": "Baseband I/Q (Quadrature)" if channels == 2 else "Demodulated Audio",
        "bits_per_sample": bits_per_sample,
        "total_samples": sample_count,
        "duration_seconds": round(duration_seconds, 2),
        "duration_formatted": f"{int(duration_seconds // 60)}m {int(duration_seconds % 60)}s",
        "center_frequency_hz": freq_hz,
        "center_frequency_mhz": round(freq_hz / 1e6, 5),
        "predicted_satellite": satellite,
        "start_time_utc": start_utc.isoformat(),
        "end_time_utc": end_utc.isoformat(),
        "sibling_images": sibling_images,
        "primary_image": sibling_images[0] if sibling_images else None
    }
