"""Calibration for decoded APT Earth-view words and telemetry margins."""
from dataclasses import dataclass

import numpy as np


# Breaks used in the project's MIRP five-zone APT model.
WORDS = (0, 121, 183, 266, 376, 533, 643, 726, 788, 908)
ANGLES = (-55.37, -48.84, -43.83, -34.83, -16.98, 16.98, 34.83, 43.83, 48.84, 55.37)
# Original width -> inclusive active columns, active-video word at first column.
LAYOUT = {1040: (48, 956, 0), 909: (0, 908, 0), 940: (0, 906, 2)}


@dataclass(frozen=True)
class ImageScanCalibration:
    active_start_column: int = 48
    active_end_column: int = 956
    scan_min_degrees: float = -55.37
    scan_max_degrees: float = 55.37
    first_word: int = 0

    @classmethod
    def for_width(cls, width):
        if width not in LAYOUT:
            raise ValueError(f"No verified APT calibration for {width}-column image")
        first, last, first_word = LAYOUT[width]
        return cls(first, last, first_word=first_word)

    @property
    def center_column(self):
        return self.active_start_column + 454 - self.first_word

    def scan_angle_for_pixel(self, column, image_width):
        if image_width <= self.active_end_column:
            raise ValueError(f"Image width {image_width} lacks active column {self.active_end_column}")
        if not self.active_start_column <= column <= self.active_end_column:
            return None
        word = self.first_word + column - self.active_start_column
        nominal = float(np.interp(word, WORDS, ANGLES))
        fraction = (nominal - ANGLES[0]) / (ANGLES[-1] - ANGLES[0])
        return self.scan_min_degrees + fraction * (self.scan_max_degrees - self.scan_min_degrees)
