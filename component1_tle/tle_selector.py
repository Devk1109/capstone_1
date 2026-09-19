from datetime import datetime, timezone


def parse_tle_epoch(tle_line1):
    """
    Extract the epoch from TLE Line 1.

    Example:
    23279.15726208

    means:
    Year = 2023
    Day of year = 279.15726208
    """

    epoch = float(tle_line1[18:32])

    year = int(epoch // 1000)
    day_of_year = epoch - year * 1000

    if year < 57:
        full_year = 2000 + year
    else:
        full_year = 1900 + year

    epoch_date = datetime(
        full_year,
        1,
        1,
        tzinfo=timezone.utc
    )

    from datetime import timedelta

    epoch_date += timedelta(
        days=day_of_year - 1
    )

    return epoch_date


def read_tle_file(filename):
    """
    Read all TLE pairs from a single TXT file.
    """

    tle_pairs = []

    with open(filename, "r") as file:
        lines = [
            line.strip()
            for line in file
            if line.strip()
        ]

    i = 0

    while i < len(lines) - 1:

        line1 = lines[i]
        line2 = lines[i + 1]

        if line1.startswith("1 ") and line2.startswith("2 "):

            tle_pairs.append(
                (line1, line2)
            )

            i += 2

        else:
            i += 1

    return tle_pairs


def select_tle(tle_file, target_time):
    """
    Select the TLE whose epoch is closest
    to the required observation time.
    """

    tle_pairs = read_tle_file(tle_file)

    if not tle_pairs:
        raise ValueError(
            "No valid TLE pairs found in the file."
        )

    closest_tle = None
    smallest_difference = None

    for line1, line2 in tle_pairs:

        tle_epoch = parse_tle_epoch(line1)

        difference = abs(
            tle_epoch - target_time
        )

        if (
            smallest_difference is None
            or difference < smallest_difference
        ):

            smallest_difference = difference

            closest_tle = (
                line1,
                line2
            )

    print("\nSelected TLE:")
    print(closest_tle[0])
    print(closest_tle[1])

    print(
        "\nTLE epoch:",
        parse_tle_epoch(closest_tle[0])
    )

    print(
        "Time difference:",
        smallest_difference
    )

    return closest_tle