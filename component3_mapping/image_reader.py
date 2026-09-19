from PIL import Image
import numpy as np

def read_image(image_path):

    image = Image.open(image_path)

    image_array = np.array(image)

    print("Image size:", image.size)
    print("Image mode:", image.mode)

    return image, image_array

import numpy as np

def resample_coordinates(
        coordinates,
        image_width
    ):
    coordinates = np.array(coordinates)
    original_indices = np.linspace(
        0,
        len(coordinates) - 1,
        len(coordinates)
    )

    new_indices = np.linspace(
        0,
        len(coordinates) - 1,
        image_width
    )

    latitudes = np.interp(
        new_indices,
        original_indices,
        coordinates[:, 0]
    )

    longitudes = np.interp(
        new_indices,
        original_indices,
        coordinates[:, 1]
    )

    return latitudes, longitudes