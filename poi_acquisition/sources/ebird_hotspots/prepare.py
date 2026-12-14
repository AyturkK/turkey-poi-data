from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path

from poi_acquisition.metadata import (
    DatasetMetadata,
    read_metadata,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR
from .fetch import (
    API_URL,
    DOWNLOAD_METADATA_PATH,
    DOWNLOADED_FILE_PATH,
    SOURCE_ID,
)

PROCESSED_DATA_DIR = DATA_DIR / "generated" / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
PROCESSED_FILE_PATH = PROCESSED_DATA_DIR / "hotspots.csv"
PROCESSED_METADATA_PATH = PROCESSED_DATA_DIR / "hotspots.meta.json"

COLUMNS: tuple[str, ...] = (
    "ebird_location_id",
    "country_code",
    "subnational1_code",
    "subnational2_code",
    "latitude",
    "longitude",
    "location_name",
    "last_observation_date",
    "species_count",
    "checklist_count",
)


def _normalize_row(raw_row: list[str]) -> list[str]:
    """Normalize a raw headerless eBird hotspot CSV row to 10 columns.

    eBird omits the last 3 columns (last_observation_date, species_count,
    checklist_count) when a hotspot has no logged observations yet.
    """
    cleaned = [cell.strip() for cell in raw_row]
    if len(cleaned) == 7:
        cleaned.extend(["", "", ""])
    elif len(cleaned) != len(COLUMNS):
        raise ValueError(
            f"Expected 7 or {len(COLUMNS)} columns in eBird CSV row, got {len(cleaned)}: {cleaned!r}"
        )
    return cleaned


def parse_hotspots_csv(csv_path: Path) -> tuple[list[list[str]], str | None]:
    """Read raw headerless eBird hotspots CSV and return (rows, max_obs_date)."""
    rows: list[list[str]] = []
    max_obs_date: str | None = None

    with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        for line_num, raw_row in enumerate(reader, start=1):
            if not raw_row or not any(cell.strip() for cell in raw_row):
                continue
            # Skip header if file already has headers.
            if line_num == 1 and raw_row[0].strip() == COLUMNS[0]:
                continue

            normalized = _normalize_row(raw_row)
            obs_date = normalized[7]
            if obs_date and (max_obs_date is None or obs_date > max_obs_date):
                max_obs_date = obs_date
            rows.append(normalized)

    if not rows:
        raise ValueError(f"No hotspot rows were parsed from '{csv_path}'.")

    return rows, max_obs_date


def _load_download_metadata() -> DatasetMetadata:
    if DOWNLOAD_METADATA_PATH.is_file():
        return read_metadata(DOWNLOAD_METADATA_PATH)

    # Preserve manual download time from file mtime when TR.meta.json is absent.
    mtime_utc = datetime.fromtimestamp(
        DOWNLOADED_FILE_PATH.stat().st_mtime, tz=timezone.utc
    )
    return DatasetMetadata(
        source_id=SOURCE_ID,
        source_url=API_URL,
        retrieved_at=mtime_utc,
    )


def prepare() -> tuple[int, str | None]:
    if not DOWNLOADED_FILE_PATH.is_file():
        raise FileNotFoundError(
            f"{DOWNLOADED_FILE_PATH} does not exist. Please run fetch.py or place TR.csv there."
        )

    download_metadata = _load_download_metadata()
    rows, max_obs_date = parse_hotspots_csv(DOWNLOADED_FILE_PATH)

    temp_path = PROCESSED_FILE_PATH.with_suffix(".csv.tmp")
    try:
        with open(temp_path, "w", encoding="utf-8-sig", newline="") as out:
            writer = csv.writer(out)
            writer.writerow(COLUMNS)
            writer.writerows(rows)
        temp_path.replace(PROCESSED_FILE_PATH)
    finally:
        temp_path.unlink(missing_ok=True)

    processed_metadata = download_metadata.model_copy(
        update={
            "prepared_at": utc_now(),
            "dataset_updated_at": max_obs_date,
            "dataset_updated_at_source": (
                "max_last_observation_date" if max_obs_date else None
            ),
            "record_updated_at_field": "last_observation_date",
            "record_updated_at_field_source": "ebird_latestObsDt",
            "records": {},
        }
    )
    write_metadata(PROCESSED_METADATA_PATH, processed_metadata)

    return len(rows), max_obs_date


if __name__ == "__main__":
    print(
        f"Preparing eBird hotspots from '{DOWNLOADED_FILE_PATH}' to '{PROCESSED_FILE_PATH}'..."
    )
    count, max_obs_date = prepare()
    print(f"Saved {count} hotspots to '{PROCESSED_FILE_PATH}' (max obs date: {max_obs_date}).")
    print(f"Saved dataset metadata to '{PROCESSED_METADATA_PATH}'.")
