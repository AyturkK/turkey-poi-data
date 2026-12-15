from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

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
FACILITIES_OUTPUT_PATH = PROCESSED_DATA_DIR / "facilities.jsonl"
CONCEPTS_OUTPUT_PATH = PROCESSED_DATA_DIR / "concepts_and_groups.jsonl"
PROCESSED_METADATA_PATH = PROCESSED_DATA_DIR / "facilities.meta.json"


def _extract_js_array(html_text: str, var_name: str) -> list[dict[str, Any]]:
    pattern = re.compile(rf"var\s+{re.escape(var_name)}\s*=\s*(\[.*?\])\s*;", re.DOTALL)
    match = pattern.search(html_text)
    if not match:
        raise ValueError(f"Could not find JS array 'var {var_name} = [...]' in HTML.")
    parsed = json.loads(match.group(1))
    if not isinstance(parsed, list):
        raise TypeError(
            f"Expected JSON list for '{var_name}', got {type(parsed).__name__}."
        )
    return parsed


def _clean_optional(value: Any) -> str | None:
    if value is None:
        return None
    cleaned = re.sub(r"\s+", " ", str(value)).strip()
    return cleaned or None


def parse_facilities_html(
    html_path: Path,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse embedded KTB facilities JSON and official type/class reference lists."""
    html_text = html_path.read_text(encoding="utf-8", errors="replace")

    raw_facilities = _extract_js_array(html_text, "jsondata")
    raw_types = _extract_js_array(html_text, "turdata")
    raw_classes = _extract_js_array(html_text, "sinifdata")

    facilities: list[dict[str, Any]] = []
    cert_type_counts: Counter[str] = Counter()
    facility_type_counts: Counter[str] = Counter()

    for item in raw_facilities:
        name = _clean_optional(item.get("tesisAdi"))
        if not name:
            continue

        cert_type = _clean_optional(item.get("belgeTuru"))
        cert_status = _clean_optional(item.get("belgeDurumu"))
        facility_type = _clean_optional(item.get("tesisTuru"))
        facility_class = _clean_optional(item.get("tesisSinifi"))

        if cert_type:
            cert_type_counts[cert_type] += 1
        if facility_type:
            facility_type_counts[facility_type] += 1

        facilities.append(
            {
                "document_no": _clean_optional(item.get("belgeNo")),
                "name": name,
                "certificate_type": cert_type,
                "certificate_status": cert_status,
                "facility_type": facility_type,
                "facility_class": facility_class,
                "province": _clean_optional(item.get("sehir")),
                "district": _clean_optional(item.get("ilce")),
                "source_url": PAGE_URL,
            }
        )

    if not facilities:
        raise ValueError(f"No facility records were parsed from '{html_path}'.")

    official_types = sorted(
        {
            cleaned
            for item in raw_types
            if (cleaned := _clean_optional(item.get("OtelAltTuru"))) is not None
        }
    )
    official_classes = sorted(
        {
            cleaned
            for item in raw_classes
            if (cleaned := _clean_optional(item.get("OtelSinifi"))) is not None
        }
    )

    concepts: list[dict[str, Any]] = [
        {
            "record_type": "taxonomy_vocabulary",
            "name": "KTB Turizm Tesisi Türleri (turdata)",
            "values": official_types,
            "observed_counts": dict(facility_type_counts.most_common()),
            "source_url": PAGE_URL,
        },
        {
            "record_type": "taxonomy_vocabulary",
            "name": "KTB Turizm Tesisi Sınıfları (sinifdata)",
            "values": official_classes,
            "source_url": PAGE_URL,
        },
        {
            "record_type": "taxonomy_vocabulary",
            "name": "KTB Belge Türleri (belgeTuru)",
            "values": sorted(cert_type_counts),
            "observed_counts": dict(cert_type_counts.most_common()),
            "source_url": PAGE_URL,
        },
    ]

    return facilities, concepts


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


def prepare() -> tuple[int, int]:
    """Prepare KTB tourism-certified facilities and classification vocabularies offline."""
    if not PAGE_HTML_PATH.is_file() or not DOWNLOAD_METADATA_PATH.is_file():
        raise FileNotFoundError(
            "Missing downloaded KTB facilities HTML or metadata. Please run fetch.py first."
        )

    download_metadata = read_metadata(DOWNLOAD_METADATA_PATH)
    facilities, concepts = parse_facilities_html(PAGE_HTML_PATH)

    _write_jsonl(FACILITIES_OUTPUT_PATH, facilities)
    _write_jsonl(CONCEPTS_OUTPUT_PATH, concepts)

    processed_metadata = download_metadata.model_copy(
        update={
            "prepared_at": utc_now(),
            "records": {},
        }
    )
    write_metadata(PROCESSED_METADATA_PATH, processed_metadata)

    return len(facilities), len(concepts)


if __name__ == "__main__":
    print(f"Preparing KTB tourism facilities to '{PROCESSED_DATA_DIR}'...")
    facilities_count, concepts_count = prepare()
    print(f"Saved {facilities_count} facilities to '{FACILITIES_OUTPUT_PATH}'.")
    print(f"Saved {concepts_count} concept records to '{CONCEPTS_OUTPUT_PATH}'.")
    print(f"Saved dataset metadata to '{PROCESSED_METADATA_PATH}'.")
