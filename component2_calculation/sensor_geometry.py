import numpy as np


def normalize(vector):
    return vector / np.linalg.norm(vector)


def create_sensor_frame(position_ecef, velocity_ecef):

    # Nadir direction
    nadir = normalize(-position_ecef)

    # Along-track direction
    along_track = normalize(velocity_ecef)

    # Cross-track direction
    cross_track = normalize(
        np.cross(along_track, nadir)
    )

    return nadir, along_track, cross_track


def generate_scan_angles(num_samples=2048):

    """
    Generate AVHRR scan angles.

    Approximately -55.4° to +55.4° from nadir.
    """

    return np.linspace(
        -55.4,
        55.4,
        num_samples
    )


def generate_look_vectors(
        nadir,
        cross_track,
        scan_angles
    ):

    look_vectors = []

    for angle_deg in scan_angles:

        theta = np.deg2rad(angle_deg)

        look_vector = (
            np.cos(theta) * nadir
            +
            np.sin(theta) * cross_track
        )

        look_vector = normalize(
            look_vector
        )

        look_vectors.append(
            look_vector
        )

    return np.array(look_vectors)


def pixel_to_scan_angle(x, image_width):

    scan_min = -55.4
    scan_max = 55.4

    return (
        scan_min
        +
        x / (image_width - 1)
        * (scan_max - scan_min)
    )