from __future__ import annotations

import json
import re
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
)

PROCESSED_DATA_DIR = DATA_DIR / "generated" / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
PROCESSED_FILE_PATH = PROCESSED_DATA_DIR / "marine_tourism_facilities.jsonl"
PROCESSED_METADATA_PATH = PROCESSED_DATA_DIR / "marine_tourism_facilities.meta.json"

_PDF_DATE_PATTERN = re.compile(
    r"^D:(\d{4})(\d{2})(\d{2})(\d{2})?(\d{2})?(\d{2})?([+-]\d{2})?'?(\d{2})?'?"
)


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = " ".join(value.replace("\xa0", " ").split())
    return cleaned or None


def _parse_pdf_date(raw_date: str | None) -> str | None:
    """Convert a PDF date string (e.g. D:20220324103046+03'00') to ISO-8601."""
    if not raw_date:
        return None
    match = _PDF_DATE_PATTERN.match(raw_date.strip())
    if not match:
        return None
    year, month, day = match.group(1), match.group(2), match.group(3)
    hour, minute, second = (
        match.group(4) or "00",
        match.group(5) or "00",
        match.group(6) or "00",
    )
    tz_hour, tz_min = match.group(7), match.group(8)
    if tz_hour and tz_min:
        return f"{year}-{month}-{day}T{hour}:{minute}:{second}{tz_hour}:{tz_min}"
    return f"{year}-{month}-{day}"


def _extract_section_title(banner_cell: str | None) -> str:
    if not banner_cell:
        return "Bilinmeyen Bölüm"
    lines = [_clean_text(line) for line in banner_cell.splitlines()]
    non_empty = [line for line in lines if line]
    if len(non_empty) >= 2:
        return non_empty[-1]
    return non_empty[0] if non_empty else "Bilinmeyen Bölüm"


def _classify_section(section_title: str) -> tuple[str, str]:
    upper = section_title.upper()
    certificate_type = (
        "turizm_yatirimi" if "YATIRIM" in upper else "turizm_isletmesi"
    )
    if "ÇEKEK" in upper:
        section_slug = "yat_cekek_yerleri"
    elif "KRUVAZİYER" in upper:
        section_slug = "kruvaziyer_gemi_limani"
    elif "RIHTIM" in upper or "İSKELE" in upper:
        section_slug = "yat_limani_ve_rihtim_iskele"
    else:
        section_slug = "yat_limanlari"
    return certificate_type, section_slug


def _split_location(raw_location: str | None) -> tuple[str | None, str | None]:
    if not raw_location:
        return None, None
    if "/" in raw_location:
        left, right = raw_location.rsplit("/", 1)
        return (left.strip() or None), (right.strip() or None)
    return None, raw_location.strip() or None


def parse_marine_facilities_pdf(pdf_path: Path) -> tuple[list[dict], str | None]:
    """Extract all 4 KTB marine tourism facility tables and the PDF ModDate."""
    records: list[dict] = []
    pdf_date: str | None = None

    with pdfplumber.open(pdf_path) as pdf:
        meta = pdf.metadata or {}
        pdf_date = _parse_pdf_date(meta.get("ModDate") or meta.get("CreationDate"))

        for page_index, page in enumerate(pdf.pages, start=1):
            for table in page.extract_tables():
                if not table or len(table[0]) < 4:
                    # Skip the 2-column summary counts table on page 2.
                    continue

                header_idx: int | None = None
                section_title = "Deniz Turizmi Tesisleri"
                for idx, raw_row in enumerate(table):
                    cells = [_clean_text(c) for c in raw_row]
                    if (cells[0] or "").lower() == "sayı" and "TESİS" in (
                        (cells[1] or "").upper()
                    ):
                        header_idx = idx
                        if idx > 0 and table[idx - 1][0]:
                            section_title = _extract_section_title(table[idx - 1][0])
                        break

                if header_idx is None:
                    continue

                certificate_type, section_slug = _classify_section(section_title)

                for raw_row in table[header_idx + 1 :]:
                    cells = [_clean_text(c) for c in raw_row]
                    if not any(cells):
                        continue
                    while len(cells) < 4:
                        cells.append(None)

                    raw_id, facility_name, facility_type, raw_location = cells[:4]
                    if not facility_name:
                        continue

                    source_row_id = int(raw_id) if raw_id and raw_id.isdigit() else None
                    district_or_locality, province = _split_location(raw_location)

                    records.append(
                        {
                            "record_id": f"{certificate_type}_{section_slug}_{source_row_id}"
                            if source_row_id is not None
                            else f"{certificate_type}_{section_slug}_{len(records) + 1}",
                            "source_row_id": source_row_id,
                            "certificate_type": certificate_type,
                            "section_title": section_title,
                            "facility_name": facility_name,
                            "facility_type": facility_type,
                            "province": province,
                            "district_or_locality": district_or_locality,
                            "raw_location": raw_location,
                            "pdf_page": page_index,
                            "source_url": PDF_URL,
                        }
                    )

    if not records:
        raise ValueError(
            f"No marine tourism facility records were parsed from '{pdf_path}'."
        )

    return records, pdf_date


def _load_download_metadata() -> DatasetMetadata:
    if DOWNLOAD_METADATA_PATH.is_file():
        return read_metadata(DOWNLOAD_METADATA_PATH)
    return DatasetMetadata(source_id=SOURCE_ID, source_url=PDF_URL)


def prepare() -> tuple[int, str | None]:
    if not DOWNLOADED_FILE_PATH.is_file():
        raise FileNotFoundError(
            f"{DOWNLOADED_FILE_PATH} does not exist. Please run fetch.py first."
        )

    download_metadata = _load_download_metadata()
    records, pdf_date = parse_marine_facilities_pdf(DOWNLOADED_FILE_PATH)

    with open(PROCESSED_FILE_PATH, "w", encoding="utf-8") as out:
        out.writelines(
            json.dumps(record, ensure_ascii=False) + "\n" for record in records
        )

    dataset_updated_at = pdf_date or download_metadata.dataset_updated_at
    dataset_updated_at_source = (
        "pdf_mod_date" if pdf_date else download_metadata.dataset_updated_at_source
    )

    processed_metadata = download_metadata.model_copy(
        update={
            "prepared_at": utc_now(),
            "dataset_updated_at": dataset_updated_at,
            "dataset_updated_at_source": dataset_updated_at_source,
            "records": {},
        }
    )
    write_metadata(PROCESSED_METADATA_PATH, processed_metadata)

    return len(records), dataset_updated_at


if __name__ == "__main__":
    print(
        f"Preparing KTB marine tourism facilities from '{DOWNLOADED_FILE_PATH}' to '{PROCESSED_FILE_PATH}'..."
    )
    count, updated_at = prepare()
    print(f"Saved {count} records to '{PROCESSED_FILE_PATH}' (pdf date: {updated_at}).")
    print(f"Saved dataset metadata to '{PROCESSED_METADATA_PATH}'.")
