"""Resample scan coordinates to match an image's pixel width."""

import numpy as np


def resample_coordinates(coordinates, image_width):
    """Interpolate latitude/longitude pairs onto ``image_width`` samples."""
    coordinates = np.asarray(coordinates, dtype=float)
    original_indices = np.linspace(0, len(coordinates) - 1, len(coordinates))
    new_indices = np.linspace(0, len(coordinates) - 1, image_width)
    latitudes = np.interp(new_indices, original_indices, coordinates[:, 0])
    longitudes = np.interp(new_indices, original_indices, coordinates[:, 1])
    return latitudes, longitudes
