from __future__ import annotations

import html
import json
import re
from collections import Counter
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
    DOWNLOAD_METADATA_PATH,
    PLACES_LIST_URL,
    PROVINCES_INDEX_PATH,
    SUBCATEGORIES_PATH,
    TOURISM_TYPES_PATH,
    province_json_path,
)

PROCESSED_DATA_DIR = DATA_DIR / "generated" / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
PLACES_OUTPUT_PATH = PROCESSED_DATA_DIR / "places.jsonl"
ACTIVITIES_EVENTS_OUTPUT_PATH = PROCESSED_DATA_DIR / "activities_and_events.jsonl"
CONCEPTS_OUTPUT_PATH = PROCESSED_DATA_DIR / "concepts_and_groups.jsonl"
PROCESSED_METADATA_PATH = PROCESSED_DATA_DIR / "places.meta.json"


def _clean_text(text: Any) -> str | None:
    if text is None:
        return None
    cleaned = re.sub(r"\s+", " ", html.unescape(str(text))).strip()
    return cleaned or None


_BOILERPLATE_TAIL_RE = re.compile(
    r"^[\wÇĞİÖŞÜçğıöşüÂÎÛâîû\s\-]+\s+(?:Gezilecek Yerler|Turizm Aktiviteleri|Etkinlikler)$",
    re.IGNORECASE,
)


def _clean_html_description(raw_html: Any) -> str:
    if not raw_html:
        return ""
    soup = BeautifulSoup(html.unescape(str(raw_html)), "html.parser")
    for anchor in soup.find_all("a"):
        anchor_text = _clean_text(anchor.get_text(" ", strip=True))
        if anchor_text and _BOILERPLATE_TAIL_RE.match(anchor_text):
            anchor.decompose()
    paragraphs = [
        cleaned
        for el in soup.find_all(["p", "li"])
        if (cleaned := _clean_text(el.get_text(" ", strip=True))) is not None
        and not _BOILERPLATE_TAIL_RE.match(cleaned)
    ]
    if paragraphs:
        return "\n\n".join(paragraphs)
    fallback = _clean_text(soup.get_text(" ", strip=True)) or ""
    return "" if _BOILERPLATE_TAIL_RE.match(fallback) else fallback


def _normalize_url(raw_url: Any) -> str | None:
    cleaned = _clean_text(raw_url)
    if not cleaned:
        return None
    if cleaned.startswith("//"):
        return f"https:{cleaned}"
    if cleaned.startswith("/"):
        return f"https://www.kulturportali.gov.tr{cleaned}"
    return cleaned


def _to_float(val: Any) -> float | None:
    if val is None or val == "":
        return None
    try:
        num = float(val)
        return num if num != 0.0 else None
    except (TypeError, ValueError):
        return None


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


def prepare() -> tuple[int, int, int]:
    """Prepare Kültür Portalı places, activities/events, and official vocabularies offline."""
    required = [
        PROVINCES_INDEX_PATH,
        TOURISM_TYPES_PATH,
        SUBCATEGORIES_PATH,
        DOWNLOAD_METADATA_PATH,
    ]
    missing = [str(p) for p in required if not p.is_file()]
    if missing:
        raise FileNotFoundError(
            "Missing downloaded Kültür Portalı file(s). Please run fetch.py first: "
            + ", ".join(missing)
        )

    download_metadata = read_metadata(DOWNLOAD_METADATA_PATH)
    provinces: list[dict[str, str]] = json.loads(
        PROVINCES_INDEX_PATH.read_text(encoding="utf-8")
    )
    tourism_types: list[dict[str, str]] = json.loads(
        TOURISM_TYPES_PATH.read_text(encoding="utf-8")
    )
    subcategories_raw: dict[str, list[dict[str, Any]]] = json.loads(
        SUBCATEGORIES_PATH.read_text(encoding="utf-8")
    )

    # Map (tablokod, turkod) -> Turkish subcategory label.
    subcat_lookup: dict[tuple[str, str], str] = {}
    for table_code, entries in subcategories_raw.items():
        for entry in entries:
            code = _clean_text(entry.get("Kod"))
            label = _clean_text(entry.get("Ad"))
            if code and label:
                subcat_lookup[(str(table_code), code)] = label

    places: list[dict[str, Any]] = []
    activities_and_events: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    place_cat_counts: Counter[str] = Counter()

    for prov in provinces:
        prov_id = prov["id"]
        prov_name = prov["name"]
        prov_file = province_json_path(prov_id)
        if not prov_file.is_file():
            raise FileNotFoundError(
                f"Missing province JSON '{prov_file}'. Please run fetch.py first."
            )

        raw_items: list[dict[str, Any]] = json.loads(
            prov_file.read_text(encoding="utf-8")
        )
        for item in raw_items:
            table_code = _clean_text(item.get("tablokod")) or ""
            item_id = _clean_text(item.get("id"))
            title = _clean_text(item.get("title"))
            if not title:
                continue

            if item_id:
                dedup_key = (table_code, item_id)
                if dedup_key in seen_keys:
                    continue
                seen_keys.add(dedup_key)

            type_code = _clean_text(item.get("turkod"))
            category_name = (
                subcat_lookup.get((table_code, type_code))
                if type_code
                else None
            ) or _clean_text(item.get("turkodAdi"))

            gallery = [
                normalized
                for img in (item.get("gallery") or [])
                if (normalized := _normalize_url(img)) is not None
            ]

            record = {
                "record_id": item_id,
                "name": title,
                "table_code": table_code or None,
                "table_name": _clean_text(item.get("tablokodadi")),
                "category_code": type_code,
                "category": category_name,
                "province": prov_name,
                "address": _clean_text(item.get("address")),
                "latitude": _to_float(item.get("latitude")),
                "longitude": _to_float(item.get("longitude")),
                "description": _clean_html_description(item.get("description")),
                "image_urls": gallery,
                "source_url": _normalize_url(item.get("url")) or PLACES_LIST_URL,
            }

            if table_code == "5":
                places.append(record)
                if category_name:
                    place_cat_counts[category_name] += 1
            else:
                activities_and_events.append(record)

    if not places:
        raise ValueError("No Gezilecek Yerler records were parsed from Kültür Portalı.")

    concepts: list[dict[str, Any]] = [
        {
            "record_type": "taxonomy_vocabulary",
            "name": "KTB Kültür Portalı Gezilecek Yer Türleri (GEZILECEK_YER_TURLERI)",
            "values": sorted(
                label
                for (tcode, _), label in subcat_lookup.items()
                if tcode == "5"
            ),
            "observed_counts": dict(place_cat_counts.most_common()),
            "source_url": PLACES_LIST_URL,
        },
        {
            "record_type": "taxonomy_vocabulary",
            "name": "KTB Kültür Portalı Turizm Aktivite Türleri (TURIZM_AKTIVITE_TURLERI)",
            "values": sorted(
                label
                for (tcode, _), label in subcat_lookup.items()
                if tcode == "22"
            ),
            "source_url": PLACES_LIST_URL,
        },
        {
            "record_type": "taxonomy_vocabulary",
            "name": "KTB Kültür Portalı Etkinlik Türleri (ETKINLIK_TURLERI)",
            "values": sorted(
                label
                for (tcode, _), label in subcat_lookup.items()
                if tcode == "3"
            ),
            "source_url": PLACES_LIST_URL,
        },
        {
            "record_type": "taxonomy_vocabulary",
            "name": "KTB Kültür Portalı Turizm Türleri (ddlTurizmTur)",
            "values": [t["name"] for t in tourism_types],
            "source_url": PLACES_LIST_URL,
        },
    ]

    _write_jsonl(PLACES_OUTPUT_PATH, places)
    _write_jsonl(ACTIVITIES_EVENTS_OUTPUT_PATH, activities_and_events)
    _write_jsonl(CONCEPTS_OUTPUT_PATH, concepts)

    processed_metadata = download_metadata.model_copy(
        update={
            "prepared_at": utc_now(),
            "records": {},
        }
    )
    write_metadata(PROCESSED_METADATA_PATH, processed_metadata)

    return len(places), len(activities_and_events), len(concepts)


if __name__ == "__main__":
    print(f"Preparing Türkiye Kültür Portalı dataset to '{PROCESSED_DATA_DIR}'...")
    places_count, act_count, concepts_count = prepare()
    print(f"Saved {places_count} places to '{PLACES_OUTPUT_PATH}'.")
    print(
        f"Saved {act_count} activities/events to '{ACTIVITIES_EVENTS_OUTPUT_PATH}'."
    )
    print(f"Saved {concepts_count} concept records to '{CONCEPTS_OUTPUT_PATH}'.")
    print(f"Saved dataset metadata to '{PROCESSED_METADATA_PATH}'.")
