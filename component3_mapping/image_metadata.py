"""Read the capture start time embedded in a satellite image."""

import re
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image


XMP_TIMESTAMP = re.compile(
    rb"<rdf:li>(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z)</rdf:li>"
)
CREATION_TIME = re.compile(
    rb"Creation Time:\s*(\d{1,2} \w{3} \d{4} \d{2}:\d{2}:\d{2}) GMT"
)
FILENAME_LOCAL_TIME = re.compile(
    r"(?P<date>\d{4}-\d{2}-\d{2})\s+"
    r"(?P<hour>\d{1,2})-(?P<minute>\d{2})(?P<meridiem>AM|PM)\b",
    re.IGNORECASE,
)


def read_image_start_time(image_path: str | Path) -> datetime:
    """Read the UTC capture time from JPEG XMP or WXtoImg comment metadata."""
    with Image.open(image_path) as image:
        xmp = image.info.get("xmp", b"")
        comment = image.info.get("comment", b"")

    if isinstance(xmp, str):
        xmp = xmp.encode("utf-8")
    if isinstance(comment, str):
        comment = comment.encode("utf-8")

    xmp_match = XMP_TIMESTAMP.search(xmp)
    if xmp_match:
        timestamp = xmp_match.group(1).decode("ascii").replace("Z", "+00:00")
        return datetime.fromisoformat(timestamp).astimezone(timezone.utc)

    comment_match = CREATION_TIME.search(comment)
    if comment_match:
        timestamp = comment_match.group(1).decode("ascii")
        return datetime.strptime(
            timestamp, "%d %b %Y %H:%M:%S"
        ).replace(tzinfo=timezone.utc)

    filename_match = FILENAME_LOCAL_TIME.search(Path(image_path).stem)
    if filename_match:
        local_text = (
            f"{filename_match['date']} {filename_match['hour']}:"
            f"{filename_match['minute']} {filename_match['meridiem'].upper()}"
        )
        local_time = datetime.strptime(local_text, "%Y-%m-%d %I:%M %p")
        return local_time.replace(tzinfo=ZoneInfo("Asia/Kolkata")).astimezone(
            timezone.utc
        )

    raise ValueError(f"No supported capture timestamp found in image metadata: {image_path}")
