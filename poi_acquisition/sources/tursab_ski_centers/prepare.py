from __future__ import annotations

import json
import re

from bs4 import BeautifulSoup, Tag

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
PROCESSED_FILE_PATH = PROCESSED_DATA_DIR / "ski_centers.jsonl"
PROCESSED_METADATA_PATH = PROCESSED_DATA_DIR / "ski_centers.meta.json"

# All 81 province names in Türkiye are single words without spaces.
_PROVINCE_CENTER_PATTERN = re.compile(r"^([^\s/-]+)(?:[\s/-]+(.+))?$")


def _clean_text(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


def _split_province_and_center(raw_name: str) -> tuple[str | None, str | None]:
    cleaned = _clean_text(raw_name)
    if not cleaned:
        return None, None
    match = _PROVINCE_CENTER_PATTERN.match(cleaned)
    if not match:
        return None, cleaned
    province = match.group(1).strip() or None
    center = match.group(2).strip() if match.group(2) else None
    return province, center


def _parse_int(value: str | None) -> int | None:
    if not value:
        return None
    cleaned = value.strip()
    return int(cleaned) if cleaned.isdigit() else None


def _extract_table_records(table: Tag) -> list[dict]:
    """Parse the TÜRSAB ski facilities table, merging multi-row `rowspan` records."""
    rows = table.find_all("tr")
    header_idx: int | None = None

    for idx, tr in enumerate(rows):
        cells = [
            _clean_text(c.get_text(" ", strip=True)).lower()
            for c in tr.find_all(["th", "td"])
        ]
        if "kayak merkezi" in cells:
            header_idx = idx
            break

    if header_idx is None:
        raise ValueError("Could not find 'Kayak Merkezi' header row in TÜRSAB table.")

    records: list[dict] = []
    continuation_rows_remaining = 0

    for tr in rows[header_idx + 1 :]:
        tds = tr.find_all(["td", "th"])
        if not tds:
            continue

        if continuation_rows_remaining > 0:
            # Continuation of a previous `rowspan` entry (e.g. Ardahan /Yalnızçam lift lines).
            extra_text = " ".join(
                t for td in tds if (t := _clean_text(td.get_text(" ", strip=True)))
            )
            if extra_text and records:
                prev = records[-1]["mechanical_facilities"]
                records[-1]["mechanical_facilities"] = (
                    f"{prev} {extra_text}".strip() if prev else extra_text
                )
            continuation_rows_remaining -= 1
            continue

        max_rowspan = max(
            (int(td["rowspan"]) for td in tds if str(td.get("rowspan", "")).isdigit()),
            default=1,
        )
        if max_rowspan > 1:
            continuation_rows_remaining = max_rowspan - 1

        values = [_clean_text(td.get_text(" ", strip=True)) for td in tds]
        while len(values) < 4:
            values.append("")

        raw_name = values[0]
        if not raw_name:
            continue

        province, ski_center_name = _split_province_and_center(raw_name)

        records.append(
            {
                "raw_name": raw_name,
                "province": province,
                "ski_center_name": ski_center_name,
                "bed_capacity": _parse_int(values[1]),
                "mechanical_facilities": values[2] or None,
                "hourly_capacity": values[3] or None,
                "source_url": PAGE_URL,
            }
        )

    return records


def _load_download_metadata() -> DatasetMetadata:
    if DOWNLOAD_METADATA_PATH.is_file():
        return read_metadata(DOWNLOAD_METADATA_PATH)
    return DatasetMetadata(source_id=SOURCE_ID, source_url=PAGE_URL)


def parse_ski_centers_html(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    table = soup.find("table")
    if table is None:
        raise ValueError("Could not find any '<table>' in TÜRSAB ski centers HTML.")

    records = _extract_table_records(table)
    if not records:
        raise ValueError("No ski center records were parsed from TÜRSAB HTML.")

    return records


def prepare() -> int:
    if not DOWNLOADED_FILE_PATH.is_file():
        raise FileNotFoundError(
            f"{DOWNLOADED_FILE_PATH} does not exist. Please run fetch.py first."
        )

    download_metadata = _load_download_metadata()

    # Read raw bytes explicitly as UTF-8 because the server omits charset in Content-Type.
    html = DOWNLOADED_FILE_PATH.read_bytes().decode("utf-8")
    records = parse_ski_centers_html(html)

    with open(PROCESSED_FILE_PATH, "w", encoding="utf-8") as out:
        out.writelines(
            json.dumps(record, ensure_ascii=False) + "\n" for record in records
        )

    # Keep dataset-level and sparse per-record metadata in a separate sidecar file.
    processed_metadata = download_metadata.model_copy(
        update={"prepared_at": utc_now(), "records": {}}
    )
    write_metadata(PROCESSED_METADATA_PATH, processed_metadata)

    return len(records)


if __name__ == "__main__":
    print(
        f"Preparing TÜRSAB ski centers dataset from '{DOWNLOADED_FILE_PATH}' to '{PROCESSED_FILE_PATH}'..."
    )
    count = prepare()
    print(f"Saved {count} records to '{PROCESSED_FILE_PATH}'.")
    print(f"Saved dataset metadata to '{PROCESSED_METADATA_PATH}'.")
