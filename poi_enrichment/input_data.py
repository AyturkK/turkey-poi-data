"""Input normalization and append-only enrichment output helpers."""

import csv
import json
from pathlib import Path


def value_from(row: dict[str, str], *keys: str) -> str | None:
    for key in keys:
        value = row.get(key, "").strip()
        if value:
            return value
    return None


def normalize_poi(row: dict[str, str]) -> dict[str, str | None]:
    source = value_from(row, "source", "source_id") or "unknown"
    source_record_id = value_from(row, "poi_id", "source_record_id", "id")
    if source_record_id is None:
        osm_type = value_from(row, "osm_type")
        osm_id = value_from(row, "osm_id")
        source_record_id = f"{osm_type}/{osm_id}" if osm_type and osm_id else None

    name = value_from(row, "name", "name_raw")
    if source_record_id is None or name is None:
        raise ValueError("Each input row must include a name and a stable POI identifier.")

    try:
        tags = json.loads(row.get("tags_json", "{}") or "{}")
    except json.JSONDecodeError:
        tags = {}
    if not isinstance(tags, dict):
        tags = {}

    address = value_from(row, "address", "address_raw") or tags.get("addr:full")
    if not address:
        street = tags.get("addr:street")
        house_number = tags.get("addr:housenumber")
        address = " ".join(part for part in (street, house_number) if part) or None

    return {
        "poi_key": f"{source}:{source_record_id}",
        "source": source,
        "source_record_id": source_record_id,
        "name": name,
        "name_tr": value_from(row, "name_tr", "name:tr"),
        "category": value_from(row, "category", "basic_category", "category_raw"),
        "cuisine": value_from(row, "cuisine", "existing_cuisine") or tags.get("cuisine"),
        "address": address,
        "city": value_from(row, "city") or tags.get("addr:city") or tags.get("addr:town"),
        "district": value_from(row, "district") or tags.get("addr:district") or tags.get("addr:suburb"),
        "latitude": value_from(row, "latitude", "lat"),
        "longitude": value_from(row, "longitude", "lon"),
        "phone": value_from(row, "phone") or tags.get("contact:phone") or tags.get("phone"),
        "website": value_from(row, "website") or tags.get("contact:website") or tags.get("website"),
        "menu_url": value_from(row, "menu_url") or tags.get("website:menu") or tags.get("menu:website"),
    }


def read_input(path: Path) -> list[dict[str, str | None]]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        return [normalize_poi(row) for row in csv.DictReader(file)]


def completed_keys(path: Path) -> set[str]:
    if not path.exists():
        return set()

    keys = set()
    with path.open(encoding="utf-8", newline="") as file:
        for line in file:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if record.get("status") == "completed":
                keys.add(record["poi"]["poi_key"])
    return keys


def append_record(path: Path, record: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="") as file:
        file.write(json.dumps(record, ensure_ascii=False) + "\n")
