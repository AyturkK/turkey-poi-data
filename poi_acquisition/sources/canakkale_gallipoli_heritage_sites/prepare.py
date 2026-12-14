from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup

from poi_acquisition.metadata import (
    read_metadata,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR
from .fetch import (
    BASE_URL,
    DOWNLOAD_METADATA_PATH,
    PAGE_HTML_PATH,
    PAGE_URL,
)

PROCESSED_DATA_DIR = DATA_DIR / "generated" / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
SITES_OUTPUT_PATH = PROCESSED_DATA_DIR / "heritage_sites.jsonl"
PROCESSED_METADATA_PATH = PROCESSED_DATA_DIR / "heritage_sites.meta.json"

_CATEGORY_LABELS: dict[str, str] = {
    "sehitlikler-ve-anitlar": "Şehitlikler ve Anıtlar",
    "muzeler": "Müzeler",
    "kaleler-ve-tabyalar": "Kaleler ve Tabyalar",
    "yabanci-mezarlik-ve-anitlar": "Yabancı Mezarlık ve Anıtlar",
    "diger-ziyaret-noktalari": "Diğer Ziyaret Noktaları",
}


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _clean_html_description(raw_html: str) -> str:
    if not raw_html:
        return ""
    decoded = html.unescape(raw_html)
    soup = BeautifulSoup(decoded, "html.parser")
    paragraphs = [
        _clean_text(p.get_text(" ", strip=True))
        for p in soup.find_all(["p", "li"])
        if p.get_text(strip=True)
    ]
    if paragraphs:
        return "\n\n".join(paragraphs)
    return _clean_text(soup.get_text(" ", strip=True))


def _parse_lat_lon(raw_locations: str) -> tuple[float | None, float | None]:
    parts = [p.strip() for p in raw_locations.split(",") if p.strip()]
    if len(parts) != 2:
        return None, None
    try:
        return float(parts[0]), float(parts[1])
    except ValueError:
        return None, None


def parse_heritage_sites_html(html_path: Path) -> list[dict[str, Any]]:
    """Parse all visiting point records from the Gallipoli createRoute HTML page."""
    soup = BeautifulSoup(
        html_path.read_text(encoding="utf-8", errors="replace"),
        "html.parser",
    )

    records: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for anchor in soup.select("a[data-locations]"):
        site_id = str(anchor.get("data-id") or "").strip()
        if site_id and site_id in seen_ids:
            continue
        if site_id:
            seen_ids.add(site_id)

        name = _clean_text(str(anchor.get("data-name") or ""))
        if not name:
            continue

        slug = str(anchor.get("data-slug") or "").strip() or None
        category_slug = str(anchor.get("data-category") or "").strip() or None
        category_label = (
            _CATEGORY_LABELS.get(category_slug, category_slug)
            if category_slug
            else None
        )
        latitude, longitude = _parse_lat_lon(str(anchor.get("data-locations") or ""))
        description = _clean_html_description(str(anchor.get("data-desc") or ""))
        source_url = f"{BASE_URL}/{slug}" if slug else PAGE_URL

        records.append(
            {
                "site_id": site_id or None,
                "slug": slug,
                "name": name,
                "category": category_label,
                "category_slug": category_slug,
                "province": "Çanakkale",
                "area": "Gelibolu Tarihi Alanı",
                "latitude": latitude,
                "longitude": longitude,
                "description": description,
                "source_url": source_url,
            }
        )

    if not records:
        raise ValueError(f"No heritage site records were parsed from '{html_path}'.")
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


def prepare() -> int:
    """Prepare Gallipoli Historical Site visiting points offline."""
    if not PAGE_HTML_PATH.is_file() or not DOWNLOAD_METADATA_PATH.is_file():
        raise FileNotFoundError(
            "Missing downloaded Gallipoli HTML or metadata. Please run fetch.py first."
        )

    download_metadata = read_metadata(DOWNLOAD_METADATA_PATH)
    records = parse_heritage_sites_html(PAGE_HTML_PATH)

    _write_jsonl(SITES_OUTPUT_PATH, records)

    processed_metadata = download_metadata.model_copy(
        update={
            "prepared_at": utc_now(),
            "records": {},
        }
    )
    write_metadata(PROCESSED_METADATA_PATH, processed_metadata)

    return len(records)


if __name__ == "__main__":
    print(f"Preparing Gallipoli heritage sites to '{SITES_OUTPUT_PATH}'...")
    count = prepare()
    print(f"Saved {count} heritage sites to '{SITES_OUTPUT_PATH}'.")
    print(f"Saved dataset metadata to '{PROCESSED_METADATA_PATH}'.")
