from PIL import Image
import numpy as np

def read_image(image_path):

    image = Image.open(image_path)

    image_array = np.array(image)

    return image, image_array
