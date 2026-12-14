from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup, Tag

from poi_acquisition.metadata import (
    read_metadata,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR
from .fetch import (
    DOWNLOAD_METADATA_PATH,
    PAGE_HTML_PATH,
    PAGE_URL,
)

PROCESSED_DATA_DIR = DATA_DIR / "generated" / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
CONCEPTS_OUTPUT_PATH = PROCESSED_DATA_DIR / "concepts_and_groups.jsonl"
PROCESSED_METADATA_PATH = PROCESSED_DATA_DIR / "concepts_and_groups.meta.json"

# Matches headings like "1. Gaziantep-Gastronomi (2015):" or "4. Kütahya-Zanaat ve Halk Sanatları (2017):"
_CITY_HEADING_RE = re.compile(
    r"^\d+\.\s*([^-\u2013\u2014]+?)\s*[-\u2013\u2014]\s*(.+?)\s*\((\d{4})\)\s*:?$"
)

_CREATIVE_FIELDS: list[str] = [
    "Gastronomi",
    "Müzik",
    "Zanaat ve Halk Sanatları",
    "Tasarım",
    "Edebiyat",
    "Film",
    "Medya Sanatları",
]


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def parse_creative_cities_html(html_path: Path) -> list[dict[str, Any]]:
    """Parse program overview and all Turkish UNESCO Creative Cities from HTML."""
    soup = BeautifulSoup(
        html_path.read_text(encoding="utf-8", errors="replace"),
        "html.parser",
    )

    first_h3 = soup.find("h3")
    if first_h3 is None or not isinstance(first_h3.parent, Tag):
        raise ValueError(f"Could not find creative city <h3> headings in '{html_path}'.")

    container = first_h3.parent
    overview_paragraphs: list[str] = []
    cities: list[dict[str, Any]] = []
    current_city: dict[str, Any] | None = None
    current_paragraphs: list[str] = []

    def _flush_city() -> None:
        if current_city is None:
            return
        current_city["description"] = "\n\n".join(current_paragraphs)
        cities.append(current_city)

    for child in container.children:
        if not isinstance(child, Tag):
            continue
        txt = _clean_text(child.get_text(" ", strip=True))
        if not txt:
            continue

        if child.name == "h3":
            match = _CITY_HEADING_RE.match(txt)
            if not match:
                raise ValueError(f"Unexpected creative city heading format: {txt!r}")
            _flush_city()
            current_city = {
                "record_type": "creative_city",
                "city": match.group(1).strip(),
                "creative_field": match.group(2).strip(),
                "designation_year": int(match.group(3)),
                "description": "",
                "source_url": PAGE_URL,
            }
            current_paragraphs = []
            continue

        if child.name != "p":
            continue

        # Skip image credit lines.
        if txt.startswith("©"):
            continue

        # Stop before application footnotes after the last city.
        if current_city is not None and (
            txt.startswith(("*UNESCO", "UNESCO Türkiye Millî Komisyonu Yönetim Kurulu"))
            or "Dünyadaki diğer Yaratıcı Şehirlere" in txt
        ):
            break

        if current_city is None:
            if txt != "UNESCO Yaratıcı Şehirler Ağı":
                overview_paragraphs.append(txt)
        else:
            current_paragraphs.append(txt)

    _flush_city()

    if not cities:
        raise ValueError(f"No creative city records were parsed from '{html_path}'.")

    records: list[dict[str, Any]] = [
        {
            "record_type": "program_overview",
            "name": "UNESCO Yaratıcı Şehirler Ağı Programı",
            "creative_fields": _CREATIVE_FIELDS,
            "description": "\n\n".join(overview_paragraphs),
            "source_url": PAGE_URL,
        },
        *cities,
    ]
    return records


def _write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    try:
        with open(temp_path, "w", encoding="utf-8") as out:
            out.writelines(
                json.dumps(record, ensure_ascii=False) + "\n"
                for record in records
            )
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


def prepare() -> tuple[int, int | None]:
    """Prepare UNESCO Creative Cities concepts_and_groups.jsonl offline."""
    if not PAGE_HTML_PATH.is_file() or not DOWNLOAD_METADATA_PATH.is_file():
        raise FileNotFoundError(
            "Missing downloaded UNESCO Creative Cities files. Please run fetch.py first."
        )

    download_metadata = read_metadata(DOWNLOAD_METADATA_PATH)
    records = parse_creative_cities_html(PAGE_HTML_PATH)

    _write_jsonl(CONCEPTS_OUTPUT_PATH, records)

    years = [
        r["designation_year"]
        for r in records
        if r.get("record_type") == "creative_city" and r.get("designation_year") is not None
    ]
    max_year = max(years) if years else None

    processed_metadata = download_metadata.model_copy(
        update={
            "prepared_at": utc_now(),
            "dataset_updated_at": str(max_year) if max_year is not None else None,
            "dataset_updated_at_source": (
                "max_designation_year" if max_year is not None else None
            ),
            "record_updated_at_field": "designation_year",
            "record_updated_at_field_source": "unesco_creative_city_designation_year",
            "records": {},
        }
    )
    write_metadata(PROCESSED_METADATA_PATH, processed_metadata)

    return len(records), max_year


if __name__ == "__main__":
    print(f"Preparing UNESCO Creative Cities to '{CONCEPTS_OUTPUT_PATH}'...")
    count, max_year = prepare()
    print(
        f"Saved {count} records to '{CONCEPTS_OUTPUT_PATH}' (max designation year: {max_year})."
    )
    print(f"Saved dataset metadata to '{PROCESSED_METADATA_PATH}'.")
