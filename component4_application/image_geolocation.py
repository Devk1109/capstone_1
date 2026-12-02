"""Application component for geolocating one satellite image."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol

from component1_tle.tle_selector import ClosestEpochTLESelector, TLE
from component2_calculation.geolocation_service import GeolocationService
from component3_mapping.image_metadata import read_image_start_time
from component3_mapping.image_reader import read_image
from component3_mapping.image_scan_calibration import ImageScanCalibration


ImageReader = Callable[[str | Path], tuple[object, object]]
StartTimeReader = Callable[[str | Path], datetime]


class TLESelector(Protocol):
    def select_from_file(self, filename: str | Path, target_time: datetime) -> TLE: ...


class ImageCalibrator(Protocol):
    @property
    def center_column(self) -> int: ...

    def scan_angle_for_pixel(self, column: int, image_width: int) -> float | None: ...


class ImageGeolocator(Protocol):
    def geolocate_image_row(
        self,
        tle_line1: str,
        tle_line2: str,
        scan_time: datetime,
        image_width: int,
    ) -> tuple[object, object]: ...


@dataclass(frozen=True)
class ImagePoint:
    row: int
    column: int
    timestamp: datetime
    latitude: float
    longitude: float


@dataclass(frozen=True)
class ImageRowResult:
    row: int
    timestamp: datetime
    latitude: float
    longitude: float


@dataclass(frozen=True)
class ImageGeolocationResult:
    image_path: Path
    image_width: int
    image_height: int
    image_start_time: datetime
    line_rate: float
    tle: TLE
    selected_rows: tuple[ImageRowResult, ...]
    center_point: ImagePoint


class ImageGeolocationComponent:
    """Own the configuration and geolocation workflow for one image instance."""

    DEFAULT_SAMPLE_ROWS = (0, 200, 400, 600, 800, 1000, 1200, 1400)

    def __init__(
        self,
        image_path: str | Path,
        tle_path: str | Path,
        *,
        line_rate: float = 2.0,
        orientation: str = "north-up",
        image_reader: ImageReader = read_image,
        start_time_reader: StartTimeReader = read_image_start_time,
        tle_selector: TLESelector | None = None,
        calibration: ImageCalibrator | None = None,
        geolocation_service: ImageGeolocator | None = None,
    ) -> None:
        if line_rate <= 0:
            raise ValueError("line_rate must be greater than zero.")

        if orientation not in ("north-up", "acquisition"):
            raise ValueError("orientation must be north-up or acquisition")
        self.orientation = orientation
        self.image_path = Path(image_path)
        self.tle_path = Path(tle_path)
        self.line_rate = line_rate
        self._image_reader = image_reader
        self._start_time_reader = start_time_reader
        self._tle_selector = tle_selector or ClosestEpochTLESelector()
        self._calibration = calibration
        self._geolocation_service = geolocation_service

    def process(
        self, sample_rows: Iterable[int] | None = None
    ) -> ImageGeolocationResult:
        """Process the configured image and return its sampled coordinates."""
        image, _ = self._image_reader(self.image_path)
        image_width, image_height = image.size
        if self._image_reader is read_image:
            image.close()
        start_time = self._start_time_reader(self.image_path)
        tle = self._tle_selector.select_from_file(self.tle_path, start_time)

        rows = self._validated_rows(sample_rows, image_height)
        calibration = self._calibration or ImageScanCalibration.for_width(image_width)
        service = self._geolocation_service or GeolocationService(
            pixel_angle_factory=calibration.scan_angle_for_pixel
        )
        center_row = image_height // 2
        midpoint = start_time + timedelta(seconds=center_row / self.line_rate)
        # Injected row-only services keep their existing scan-order contract.
        direction = getattr(service, "is_ascending", None)
        flipped = self.orientation == "north-up" and direction is not None and direction(
            tle.line1, tle.line2, midpoint
        )
        if flipped:
            center_row = image_height - 1 - center_row
        rows_to_process = tuple(dict.fromkeys((*rows, center_row)))
        row_results: dict[int, ImageRowResult] = {}
        center_column = calibration.center_column
        center_point = None

        for row in rows_to_process:
            scan_row = image_height - 1 - row if flipped else row
            timestamp = start_time + timedelta(seconds=scan_row / self.line_rate)
            latitudes, longitudes = service.geolocate_image_row(
                tle.line1, tle.line2, timestamp, image_width
            )
            latitude = float(latitudes[center_column])
            longitude = float(longitudes[center_column])
            row_results[row] = ImageRowResult(
                row=row,
                timestamp=timestamp,
                latitude=latitude,
                longitude=longitude,
            )
            if row == center_row:
                center_point = ImagePoint(
                    row=row,
                    column=image_width - 1 - center_column if flipped else center_column,
                    timestamp=timestamp,
                    latitude=latitude,
                    longitude=longitude,
                )

        assert center_point is not None
        return ImageGeolocationResult(
            image_path=self.image_path,
            image_width=image_width,
            image_height=image_height,
            image_start_time=start_time,
            line_rate=self.line_rate,
            tle=tle,
            selected_rows=tuple(row_results[row] for row in rows),
            center_point=center_point,
        )

    def _validated_rows(
        self, sample_rows: Iterable[int] | None, image_height: int
    ) -> tuple[int, ...]:
        candidates = (
            self.DEFAULT_SAMPLE_ROWS if sample_rows is None else tuple(sample_rows)
        )
        rows = tuple(dict.fromkeys(row for row in candidates if 0 <= row < image_height))
        final_row = image_height - 1
        if final_row not in rows:
            rows += (final_row,)
        return rows
