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


SATELLITE_NORAD_IDS = {
    "noaa18": "28654",
    "noaa-18": "28654",
    "18": "28654",
    "28654": "28654",
    "noaa19": "33591",
    "noaa-19": "33591",
    "19": "33591",
    "33591": "33591",
}


def read_tle_file(filename, satellite=None):
    """
    Read all TLE pairs from a single TXT file.
    Optionally filter by satellite name ('noaa18', 'noaa19') or NORAD catalog ID.
    """

    target_norad = None
    if satellite is not None:
        key = str(satellite).strip().lower()
        target_norad = SATELLITE_NORAD_IDS.get(key, key)

    tle_pairs = []

    with open(filename, "r") as file:
        lines = [
            line.strip()
            for line in file
            if line.strip() and not line.strip().startswith("#")
        ]

    i = 0

    while i < len(lines) - 1:

        line1 = lines[i]
        line2 = lines[i + 1]

        if line1.startswith("1 ") and line2.startswith("2 "):
            sat_id = line1[2:7].strip()
            if target_norad is None or sat_id == target_norad:
                tle_pairs.append(
                    (line1, line2)
                )

            i += 2

        else:
            i += 1

    return tle_pairs


def select_tle(tle_file, target_time, satellite=None):
    """
    Select the TLE whose epoch is closest
    to the required observation time.
    Optionally filters by satellite ('noaa18', 'noaa19', or NORAD ID).
    """

    tle_pairs = read_tle_file(tle_file, satellite=satellite)

    if not tle_pairs:
        # Fallback to reading without satellite filter if file was satellite-specific
        tle_pairs = read_tle_file(tle_file)
        if not tle_pairs:
            raise ValueError(
                f"No valid TLE pairs found in {tle_file} for satellite '{satellite}'."
            )

    closest_tle = None
    smallest_difference = None

    for line1, line2 in tle_pairs:
        tle_epoch = parse_tle_epoch(line1)
        difference = abs(tle_epoch - target_time)
        if smallest_difference is None or difference < smallest_difference:
            smallest_difference = difference
            closest_tle = (line1, line2)

    from datetime import timedelta

    target_norad = None
    if satellite is not None:
        key = str(satellite).strip().lower()
        target_norad = SATELLITE_NORAD_IDS.get(key, key)

    # If best available local TLE is > 5 days old, query IAU SatChecker (Space-Track)
    if smallest_difference is None or smallest_difference > timedelta(days=5):
        norad_query = target_norad or "33591"
        try:
            import urllib.request
            import json
            # Compute Julian Date
            a = (14 - target_time.month) // 12
            y = target_time.year + 4800 - a
            m = target_time.month + 12 * a - 3
            jdn = target_time.day + (153 * m + 2) // 5 + 365 * y + y // 4 - y // 100 + y // 400 - 32045
            jd = jdn + (target_time.hour - 12) / 24.0 + target_time.minute / 1440.0 + target_time.second / 86400.0

            url = f"https://satchecker.cps.iau.org/tools/get-nearest-tle/?id={norad_query}&id_type=catalog&epoch={jd}"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if data and "orbital_data" in data[0] and data[0]["orbital_data"]:
                    orb = data[0]["orbital_data"][0]
                    l1, l2 = orb.get("tle_line1"), orb.get("tle_line2")
                    if l1 and l2:
                        closest_tle = (l1.strip(), l2.strip())
                        smallest_difference = abs(parse_tle_epoch(l1) - target_time)
                        # Cache to local file
                        try:
                            with open(tle_file, "a") as f:
                                f.write(f"\n# Auto-cached Space-Track TLE from SatChecker ({orb.get('satellite_name')})\n")
                                f.write(f"{l1.strip()}\n{l2.strip()}\n")
                        except Exception:
                            pass
        except Exception as e:
            print(f"Online TLE fallback check: {e}")

    norad_cat = closest_tle[0][2:7].strip()
    sat_label = "NOAA-18" if norad_cat == "28654" else ("NOAA-19" if norad_cat == "33591" else f"NORAD {norad_cat}")

    print(f"\nSelected TLE for {sat_label} (NORAD {norad_cat}):")
    print(closest_tle[0])
    print(closest_tle[1])

    print(
        "TLE epoch:",
        parse_tle_epoch(closest_tle[0])
    )

    print(
        "Time difference:",
        smallest_difference
    )

    return closest_tle