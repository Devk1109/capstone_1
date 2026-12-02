"""Read TLE records and select the record nearest an observation time."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable


@dataclass(frozen=True)
class TLE:
    line1: str
    line2: str

    @property
    def epoch(self) -> datetime:
        return parse_tle_epoch(self.line1)


class TLEFileReader:
    """Responsible only for turning a text file into valid TLE pairs."""

    def read(self, filename: str | Path) -> list[TLE]:
        with open(filename, "r", encoding="utf-8") as file:
            lines = [line.strip() for line in file if line.strip()]

        records = []
        index = 0
        while index < len(lines) - 1:
            line1, line2 = lines[index:index + 2]
            if line1.startswith("1 ") and line2.startswith("2 "):
                records.append(TLE(line1, line2))
                index += 2
            else:
                index += 1
        return records


def audit_archive(records: Iterable[TLE], norad_id: str = "33591") -> list[str]:
    """Report quality issues without changing selection, filtering, or epochs."""
    warnings = []
    for index, record in enumerate(records, start=1):
        for number, line in enumerate((record.line1, record.line2), start=1):
            label = f"TLE pair {index}, line {number}"
            if len(line) != 69 or not line[-1:].isdigit():
                warnings.append(f"{label}: invalid length or missing checksum digit")
                continue
            checksum = sum(int(c) if c.isdigit() else int(c == "-") for c in line[:68]) % 10
            if checksum != int(line[68]):
                warnings.append(f"{label}: checksum mismatch")
            if line[2:7] != norad_id:
                warnings.append(f"{label}: expected catalog {norad_id}, found {line[2:7]}")
        try:
            epoch = record.epoch
            if epoch.strftime("%y") != record.line1[18:20]:
                warnings.append(f"TLE pair {index}: epoch falls outside encoded year")
        except (ValueError, OverflowError):
            warnings.append(f"TLE pair {index}: invalid epoch")
    return warnings


class ClosestEpochTLESelector:
    """Select a TLE by epoch; the source of records is injected."""

    def __init__(self, reader: TLEFileReader | None = None):
        self._reader = reader or TLEFileReader()

    def select(self, records: Iterable[TLE], target_time: datetime) -> TLE:
        records = list(records)
        if not records:
            raise ValueError("No valid TLE pairs found in the file.")
        return min(records, key=lambda record: abs(record.epoch - target_time))

    def select_from_file(self, filename: str | Path, target_time: datetime) -> TLE:
        return self.select(self._reader.read(filename), target_time)


def parse_tle_epoch(tle_line1: str) -> datetime:
    """Extract and return the UTC epoch encoded in TLE Line 1."""
    epoch = float(tle_line1[18:32])
    year = int(epoch // 1000)
    day_of_year = epoch - year * 1000
    full_year = 2000 + year if year < 57 else 1900 + year
    epoch_date = datetime(full_year, 1, 1, tzinfo=timezone.utc)
    return epoch_date + timedelta(days=day_of_year - 1)


def read_tle_file(filename: str | Path) -> list[tuple[str, str]]:
    """Compatibility function returning the file's line pairs."""
    return [(tle.line1, tle.line2) for tle in TLEFileReader().read(filename)]


def select_tle(tle_file: str | Path, target_time: datetime) -> tuple[str, str]:
    """Compatibility entry point that preserves the existing console output."""
    selector = ClosestEpochTLESelector()
    selected = selector.select_from_file(tle_file, target_time)
    print("\nSelected TLE:")
    print(selected.line1)
    print(selected.line2)
    print("\nTLE epoch:", selected.epoch)
    print("Time difference:", abs(selected.epoch - target_time))
    return selected.line1, selected.line2
