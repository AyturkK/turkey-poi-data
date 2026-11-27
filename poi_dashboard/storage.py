import csv
import json
import random
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from poi_dashboard.paths import (
    JOB_PATH,
    MANIFEST_PATH,
    PROGRESS_PATH,
)
from poi_sources import list_sources


def read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def read_manifest() -> dict:
    return read_json(MANIFEST_PATH)


def read_sources() -> list[dict]:
    return list_sources()


def read_progress() -> dict:
    return read_json(PROGRESS_PATH)


def read_job() -> dict:
    return read_json(JOB_PATH)


def progress_is_active(progress: dict, stale_after_seconds: int = 120) -> bool:
    if progress.get("state") != "running":
        return False
    try:
        updated = datetime.fromisoformat(progress["updated_at_utc"])
    except (KeyError, ValueError):
        return False
    age = (datetime.now(timezone.utc) - updated).total_seconds()
    return age < stale_after_seconds


def summarize_csv(
    path: Path, size: int, modified_ns: int, poi_keys: tuple[str, ...]
) -> dict:
    type_counts = Counter()
    category_counts = Counter()
    rows = named = malformed_tags = 0
    missing_coordinates = invalid_coordinates = 0
    samples = []
    sample_rng = random.Random(42)

    with path.open("r", encoding="utf-8-sig", newline="") as source:
        for record in csv.DictReader(source):
            rows += 1
            type_counts[record["osm_type"]] += 1
            named += bool(record.get("name"))
            lat, lon = record.get("lat", "").strip(), record.get("lon", "").strip()
            if not lat or not lon:
                missing_coordinates += 1
            else:
                try:
                    latitude, longitude = float(lat), float(lon)
                    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                        invalid_coordinates += 1
                except ValueError:
                    invalid_coordinates += 1
            try:
                tags = json.loads(record["tags_json"])
            except (KeyError, json.JSONDecodeError):
                malformed_tags += 1
                tags = {}
            for key in poi_keys:
                if key in tags:
                    category_counts[f"{key}={tags[key]}"] += 1
            if record.get("name"):
                sample = {
                    "name": record["name"],
                    "name:tr": record.get("name:tr", ""),
                    "osm_type": record["osm_type"],
                    "osm_id": record["osm_id"],
                    "category": ", ".join(
                        f"{key}={tags[key]}" for key in poi_keys if key in tags
                    ),
                }
                if len(samples) < 18:
                    samples.append(sample)
                else:
                    index = sample_rng.randrange(named)
                    if index < len(samples):
                        samples[index] = sample

    return {
        "rows": rows,
        "named_rows": named,
        "unnamed_rows": rows - named,
        "missing_coordinates": missing_coordinates,
        "invalid_coordinates": invalid_coordinates,
        "duplicate_name_location": None,
        "type_counts": dict(type_counts),
        "top_categories": category_counts.most_common(20),
        "malformed_tags": malformed_tags,
        "samples": samples,
        "source_size": size,
        "source_modified_ns": modified_ns,
    }


def summarize_observations_csv(path: Path, size: int, modified_ns: int) -> dict:
    categories = Counter()
    quality_flags = Counter()
    rows = named = missing_coordinates = invalid_coordinates = 0
    duplicate_name_location = 0
    seen_name_locations = set()
    samples = []

    with path.open("r", encoding="utf-8-sig", newline="") as source:
        for record in csv.DictReader(source):
            rows += 1
            name = record.get("name_raw", "").strip()
            named += bool(name)
            latitude_raw = record.get("latitude", "").strip()
            longitude_raw = record.get("longitude", "").strip()
            if not latitude_raw or not longitude_raw:
                missing_coordinates += 1
            else:
                try:
                    latitude, longitude = float(latitude_raw), float(longitude_raw)
                    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                        invalid_coordinates += 1
                    elif name:
                        key = (name.casefold(), round(latitude, 5), round(longitude, 5))
                        if key in seen_name_locations:
                            duplicate_name_location += 1
                        else:
                            seen_name_locations.add(key)
                except ValueError:
                    invalid_coordinates += 1
            categories[record.get("category_raw", "").strip() or "(boş)"] += 1
            for flag in filter(None, record.get("quality_flags", "").split(";")):
                quality_flags[flag] += 1
            if len(samples) < 100:
                samples.append(record)

    return {
        "rows": rows,
        "named_rows": named,
        "unnamed_rows": rows - named,
        "missing_coordinates": missing_coordinates,
        "invalid_coordinates": invalid_coordinates,
        "duplicate_name_location": duplicate_name_location,
        "top_categories": categories.most_common(20),
        "quality_flags": dict(quality_flags),
        "malformed_tags": 0,
        "samples": samples,
        "source_size": size,
        "source_modified_ns": modified_ns,
    }


def search_records(
    path: Path,
    source_id: str,
    query: str,
    poi_keys: tuple[str, ...],
    limit: int = 100,
    quality_filter: str = "all",
    category_filter: str = "all",
) -> list[dict]:
    query = query.strip().casefold()
    records = []

    with path.open("r", encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            if source_id == "osm_geofabrik_turkey":
                tags = json.loads(row["tags_json"])
                categories = ", ".join(
                    f"{key}={tags[key]}" for key in poi_keys if key in tags
                )
                record = {
                    "Ad": row.get("name", ""),
                    "Türkçe ad": row.get("name:tr", ""),
                    "Kategori": categories,
                    "OSM türü": row.get("osm_type", ""),
                    "OSM kimliği": row.get("osm_id", ""),
                    "Enlem": row.get("lat", ""),
                    "Boylam": row.get("lon", ""),
                    "Etiketler": row.get("tags_json", ""),
                }
                searchable = " ".join((row.get("name", ""), row.get("name:tr", ""), categories, row.get("tags_json", "")))
                name = row.get("name", "")
                latitude, longitude = row.get("lat", ""), row.get("lon", "")
            else:
                details = {}
                try:
                    details = json.loads(row.get("raw_record_json", "{}"))
                except json.JSONDecodeError:
                    pass
                record = {
                    "Kaynak kayıt kimliği": row.get("source_record_id", ""),
                    "Ad": row.get("name_raw", ""),
                    "Kaynak türü": row.get("category_raw", ""),
                    "Açıklama": row.get("description_raw", ""),
                    "Adres": row.get("address_raw", ""),
                    "Enlem": row.get("latitude", ""),
                    "Boylam": row.get("longitude", ""),
                    "Açılış": row.get("opening_time_raw", ""),
                    "Kapanış": row.get("closing_time_raw", ""),
                    "Telefon": row.get("phone_raw", ""),
                    "Kalite bayrağı": row.get("quality_flags", ""),
                }
                if source_id == "geonames_turkey":
                    record.update({
                        "Alternatif adlar": details.get("alternate_names", ""),
                        "Sınıf": details.get("feature_class", ""),
                        "İdari kodlar": ", ".join(
                            value for value in (details.get("admin1", ""), details.get("admin2", "")) if value
                        ),
                        "Nüfus": details.get("population", ""),
                        "Son değişiklik": details.get("modified", ""),
                    })
                elif details:
                    record["Ek ayrıntılar"] = json.dumps(details, ensure_ascii=False)
                searchable = " ".join(row.values())
                name = row.get("name_raw", "")
                latitude, longitude = row.get("latitude", ""), row.get("longitude", "")

            try:
                has_invalid_coordinates = bool(latitude and longitude) and not (
                    -90 <= float(latitude) <= 90 and -180 <= float(longitude) <= 180
                )
            except ValueError:
                has_invalid_coordinates = True
            if quality_filter == "missing_name" and name.strip():
                continue
            if quality_filter == "missing_coordinates" and latitude.strip() and longitude.strip():
                continue
            if quality_filter == "invalid_coordinates" and not has_invalid_coordinates:
                continue
            if quality_filter == "source_flags" and not row.get("quality_flags", "").strip():
                continue
            if category_filter != "all":
                if source_id == "osm_geofabrik_turkey":
                    if category_filter not in categories.split(", "):
                        continue
                elif row.get("category_raw", "").strip() != category_filter:
                    continue

            if not query or query in searchable.casefold():
                records.append(record)
                if len(records) >= limit:
                    break

    return records
