from __future__ import annotations

import json

from bs4 import BeautifulSoup

from poi_acquisition.metadata import (
    DatasetMetadata,
    read_metadata,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR
from .fetch import (
    DOWNLOAD_METADATA_PATH,
    DOWNLOADED_FILE_PATH,
    PAGE_URL,
    SOURCE_ID,
)

PROCESSED_DATA_DIR = DATA_DIR / "generated" / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
PROCESSED_FILE_PATH = PROCESSED_DATA_DIR / "mountains.jsonl"
PROCESSED_METADATA_PATH = PROCESSED_DATA_DIR / "mountains.meta.json"


def _clean_text(text: str | None) -> str | None:
    if text is None:
        return None
    cleaned = " ".join(text.replace("\xa0", " ").split())
    return cleaned or None


def _parse_int(value: str | None) -> int | None:
    if not value:
        return None
    cleaned = value.strip()
    return int(cleaned) if cleaned.isdigit() else None


def parse_mountains_html(html: str) -> list[dict]:
    """Parse the 81-province highest-mountains table from TDF HTML."""
    soup = BeautifulSoup(html, "lxml")
    table = soup.find("table")
    if table is None:
        raise ValueError("Could not find '<table>' in TDF mountains HTML.")

    rows = table.find_all("tr")
    header_idx: int | None = None
    for idx, tr in enumerate(rows):
        cells = [_clean_text(c.get_text(" ", strip=True)) or "" for c in tr.find_all(["th", "td"])]
        if any("plaka" in c.lower() for c in cells) and any("dağ" in c.lower() for c in cells):
            header_idx = idx
            break

    if header_idx is None:
        raise ValueError("Could not find header row in TDF mountains table.")

    records: list[dict] = []
    for tr in rows[header_idx + 1 :]:
        cells = [_clean_text(c.get_text(" ", strip=True)) for c in tr.find_all(["th", "td"])]
        if not any(cells):
            continue
        while len(cells) < 6:
            cells.append(None)

        plate_code, alt_rank, province, province_alt, mountain_name, elevation_raw = cells[:6]
        if not province and not mountain_name:
            continue

        records.append(
            {
                "province_plate_code": plate_code,
                "province_altitude_rank": _parse_int(alt_rank),
                "province": province,
                "province_altitude_m": _parse_int(province_alt),
                "mountain_name": mountain_name,
                "mountain_elevation_m": _parse_int(elevation_raw),
                "mountain_elevation_raw": elevation_raw,
                "source_url": PAGE_URL,
            }
        )

    if not records:
        raise ValueError("No mountain records were parsed from TDF HTML.")

    return records


def _load_download_metadata() -> DatasetMetadata:
    if DOWNLOAD_METADATA_PATH.is_file():
        return read_metadata(DOWNLOAD_METADATA_PATH)
    return DatasetMetadata(source_id=SOURCE_ID, source_url=PAGE_URL)


def prepare() -> int:
    if not DOWNLOADED_FILE_PATH.is_file():
        raise FileNotFoundError(
            f"{DOWNLOADED_FILE_PATH} does not exist. Please run fetch.py first."
        )

    download_metadata = _load_download_metadata()
    html = DOWNLOADED_FILE_PATH.read_bytes().decode("utf-8", errors="replace")
    records = parse_mountains_html(html)

    with open(PROCESSED_FILE_PATH, "w", encoding="utf-8") as out:
        out.writelines(
            json.dumps(record, ensure_ascii=False) + "\n" for record in records
        )

    processed_metadata = download_metadata.model_copy(
        update={"prepared_at": utc_now(), "records": {}}
    )
    write_metadata(PROCESSED_METADATA_PATH, processed_metadata)

    return len(records)


if __name__ == "__main__":
    print(
        f"Preparing TDF mountains dataset from '{DOWNLOADED_FILE_PATH}' to '{PROCESSED_FILE_PATH}'..."
    )
    count = prepare()
    print(f"Saved {count} records to '{PROCESSED_FILE_PATH}'.")
    print(f"Saved dataset metadata to '{PROCESSED_METADATA_PATH}'.")
