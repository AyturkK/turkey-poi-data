from __future__ import annotations

import json
from pathlib import Path

import pdfplumber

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
    PDF_URL,
    SOURCE_ID,
    extract_date_from_filename,
)

PROCESSED_DATA_DIR = DATA_DIR / "generated" / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
PROCESSED_FILE_PATH = PROCESSED_DATA_DIR / "thermal_facilities.jsonl"
PROCESSED_METADATA_PATH = PROCESSED_DATA_DIR / "thermal_facilities.meta.json"

_SECTION_HEADERS: dict[str, tuple[str, str]] = {
    "kaplıca tesisleri": ("kaplica", "Kaplıca Tesisleri"),
    "peloid tesis listesi": ("peloid", "Peloid Tesis Listesi"),
    "talassoterapi tesis listesi": ("talassoterapi", "Talassoterapi Tesis Listesi"),
}


def _clean_cell(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = " ".join(value.replace("\xa0", " ").split())
    return cleaned or None


def _is_header_row(cells: list[str | None]) -> bool:
    return (
        len(cells) >= 3
        and (cells[0] or "").upper() == "ID"
        and (cells[1] or "").upper() in ("İL", "IL")
    )


def parse_thermal_facilities_pdf(pdf_path: Path) -> list[dict]:
    """Extract Kaplıca, Peloid, and Talassoterapi facility rows from the HSGM PDF."""
    records: list[dict] = []
    current_type = "kaplica"
    current_label = "Kaplıca Tesisleri"

    with pdfplumber.open(pdf_path) as pdf:
        for page_index, page in enumerate(pdf.pages, start=1):
            for table in page.extract_tables():
                for raw_row in table:
                    cells = [_clean_cell(c) for c in raw_row]
                    if not any(cells):
                        continue
                    if _is_header_row(cells):
                        continue

                    first_lower = (cells[0] or "").lower()
                    if first_lower in _SECTION_HEADERS and all(
                        c is None for c in cells[1:]
                    ):
                        current_type, current_label = _SECTION_HEADERS[first_lower]
                        continue

                    while len(cells) < 5:
                        cells.append(None)

                    raw_id, province, facility_name, owner, address = cells[:5]

                    # Merge wrapped continuation row if ID is missing.
                    if raw_id is None and records:
                        prev = records[-1]
                        for field, extra in (
                            ("province", province),
                            ("facility_name", facility_name),
                            ("owner", owner),
                            ("address", address),
                        ):
                            if extra:
                                prev[field] = (
                                    f"{prev[field]} {extra}".strip()
                                    if prev[field]
                                    else extra
                                )
                        continue

                    source_row_id = int(raw_id) if raw_id and raw_id.isdigit() else None

                    records.append(
                        {
                            "record_id": f"{current_type}_{source_row_id}"
                            if source_row_id is not None
                            else f"{current_type}_p{page_index}_{len(records) + 1}",
                            "source_row_id": source_row_id,
                            "facility_type": current_type,
                            "facility_type_label": current_label,
                            "province": province,
                            "facility_name": facility_name,
                            "owner": owner,
                            "address": address,
                            "pdf_page": page_index,
                            "source_url": PDF_URL,
                        }
                    )

    if not records:
        raise ValueError(f"No thermal facility records were parsed from '{pdf_path}'.")

    return records


def _load_download_metadata() -> DatasetMetadata:
    if DOWNLOAD_METADATA_PATH.is_file():
        return read_metadata(DOWNLOAD_METADATA_PATH)
    filename_date = extract_date_from_filename(PDF_URL)
    return DatasetMetadata(
        source_id=SOURCE_ID,
        source_url=PDF_URL,
        dataset_updated_at=filename_date,
        dataset_updated_at_source="filename_date" if filename_date else None,
    )


def prepare() -> int:
    if not DOWNLOADED_FILE_PATH.is_file():
        raise FileNotFoundError(
            f"{DOWNLOADED_FILE_PATH} does not exist. Please run fetch.py first."
        )

    download_metadata = _load_download_metadata()
    records = parse_thermal_facilities_pdf(DOWNLOADED_FILE_PATH)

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
        f"Preparing Sağlık Bakanlığı thermal facilities from '{DOWNLOADED_FILE_PATH}' to '{PROCESSED_FILE_PATH}'..."
    )
    count = prepare()
    print(f"Saved {count} records to '{PROCESSED_FILE_PATH}'.")
    print(f"Saved dataset metadata to '{PROCESSED_METADATA_PATH}'.")
