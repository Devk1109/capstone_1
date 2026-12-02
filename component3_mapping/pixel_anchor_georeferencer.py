"""Pixel anchored placement for an already calculated image geolocation mesh.

This module is intentionally independent of the map renderer. It keeps the
sensor-derived local shape of the swath, while expressing every mesh pixel in
Web Mercator relative to one image pixel whose geographic coordinate is known.
Passing a different trusted reference coordinate lets callers correct a
systematic offset; passing the calculated center coordinate preserves the
current sensor solution exactly.
"""

from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np


WEB_MERCATOR_RADIUS = 6_378_137.0
MAX_MERCATOR_LATITUDE = 85.05112878


@dataclass(frozen=True)
class PixelAnchor:
    row: int
    column: int
    latitude: float
    longitude: float


class PixelAnchorGeoreferencer:
    """Rebase a pixel-coordinate mesh on a specified image pixel."""

    @staticmethod
    def project(latitude: float, longitude: float) -> tuple[float, float]:
        latitude = max(-MAX_MERCATOR_LATITUDE, min(MAX_MERCATOR_LATITUDE, latitude))
        lat_rad = math.radians(latitude)
        return (
            WEB_MERCATOR_RADIUS * math.radians(longitude),
            WEB_MERCATOR_RADIUS * math.log(math.tan(math.pi / 4 + lat_rad / 2)),
        )

    @staticmethod
    def unproject(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        longitude = np.degrees(x / WEB_MERCATOR_RADIUS)
        latitude = np.degrees(2 * np.arctan(np.exp(y / WEB_MERCATOR_RADIUS)) - math.pi / 2)
        return latitude, longitude

    @staticmethod
    def _interpolate_mesh(
        values: np.ndarray, rows: np.ndarray, columns: np.ndarray, row: int, column: int
    ) -> float:
        """Bilinearly interpolate a mesh value at an arbitrary image pixel."""
        row_hi = int(np.searchsorted(rows, row, side="right"))
        col_hi = int(np.searchsorted(columns, column, side="right"))
        row_lo, row_hi = max(0, row_hi - 1), min(len(rows) - 1, row_hi)
        col_lo, col_hi = max(0, col_hi - 1), min(len(columns) - 1, col_hi)
        row_fraction = 0.0 if row_lo == row_hi else (row - rows[row_lo]) / (rows[row_hi] - rows[row_lo])
        col_fraction = 0.0 if col_lo == col_hi else (column - columns[col_lo]) / (columns[col_hi] - columns[col_lo])
        top = values[row_lo, col_lo] * (1 - col_fraction) + values[row_lo, col_hi] * col_fraction
        bottom = values[row_hi, col_lo] * (1 - col_fraction) + values[row_hi, col_hi] * col_fraction
        return float(top * (1 - row_fraction) + bottom * row_fraction)

    def anchor_mesh(
        self,
        latitude_mesh: np.ndarray,
        longitude_mesh: np.ndarray,
        rows: list[int],
        columns: list[int],
        anchor: PixelAnchor,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Return lat/lon meshes with the anchor pixel at its reference point.

        Relative mesh offsets are measured in projected metres to match the
        Web Mercator map overlay. A reference coordinate can be supplied by a
        caller; no empirical or hidden offset is introduced here.
        """
        if latitude_mesh.shape != longitude_mesh.shape:
            raise ValueError("Latitude and longitude meshes must have equal shapes.")
        if latitude_mesh.shape != (len(rows), len(columns)):
            raise ValueError("Mesh dimensions do not match the supplied pixel rows and columns.")
        if not rows or not columns or not rows[0] <= anchor.row <= rows[-1] or not columns[0] <= anchor.column <= columns[-1]:
            raise ValueError("Reference pixel lies outside the geolocation mesh.")

        x = np.empty(latitude_mesh.shape, dtype=np.float64)
        y = np.empty(latitude_mesh.shape, dtype=np.float64)
        for index in np.ndindex(latitude_mesh.shape):
            x[index], y[index] = self.project(float(latitude_mesh[index]), float(longitude_mesh[index]))

        row_values = np.asarray(rows, dtype=np.float64)
        col_values = np.asarray(columns, dtype=np.float64)
        calculated_x = self._interpolate_mesh(x, row_values, col_values, anchor.row, anchor.column)
        calculated_y = self._interpolate_mesh(y, row_values, col_values, anchor.row, anchor.column)
        reference_x, reference_y = self.project(anchor.latitude, anchor.longitude)
        latitude, longitude = self.unproject(x + reference_x - calculated_x, y + reference_y - calculated_y)
        return latitude.astype(np.float32), longitude.astype(np.float32)
