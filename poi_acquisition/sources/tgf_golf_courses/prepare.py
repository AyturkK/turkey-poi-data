from __future__ import annotations

import csv
import json
import re
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup

from poi_acquisition.metadata import (
    DatasetMetadata,
    read_metadata,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR
from .fetch import ALL_COURSES_URL, DOWNLOAD_METADATA_PATH, SOURCE_ID
from .fetch_details import course_detail_path
from .prepare_index import COURSES_INDEX_PATH

PROCESSED_DATA_DIR = DATA_DIR / "generated" / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
PROCESSED_FILE_PATH = PROCESSED_DATA_DIR / "golf_courses.jsonl"
PROCESSED_METADATA_PATH = PROCESSED_DATA_DIR / "golf_courses.meta.json"

_COORD_PAIR_PATTERN = re.compile(r"(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)")
_PB_LAT_PATTERN = re.compile(r"!3d(-?\d+(?:\.\d+)?)")
_PB_LON_PATTERN = re.compile(r"!2d(-?\d+(?:\.\d+)?)")


def _clean_text(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


def _extract_info_fields(soup: BeautifulSoup) -> dict[str, str]:
    """Extract label-value pairs from the facility info table."""
    fields: dict[str, str] = {}
    for tr in soup.find_all("tr"):
        tds = tr.find_all("td", recursive=False)
        if not tds:
            continue
        values = [_clean_text(td.get_text(" ", strip=True)) for td in tds]
        idx = 0
        while idx < len(values) - 1:
            cell = values[idx]
            if cell.endswith(":") and len(cell) > 1:
                label = cell[:-1].strip().lower()
                val = values[idx + 1].strip()
                if val:
                    fields[label] = val
                idx += 2
            else:
                idx += 1
    return fields


def _extract_facilities(soup: BeautifulSoup) -> list[str]:
    """Extract facility features from the table headed by 'Tesisler:'."""
    for table in soup.find_all("table"):
        first_tr = table.find("tr")
        if first_tr is None:
            continue
        header = _clean_text(first_tr.get_text(" ", strip=True)).lower()
        if not header.startswith("tesisler"):
            continue

        items: list[str] = []
        seen: set[str] = set()
        for tr in table.find_all("tr")[1:]:
            for td in tr.find_all("td"):
                text = _clean_text(td.get_text(" ", strip=True))
                if text and text not in seen:
                    seen.add(text)
                    items.append(text)
        return items

    return []


def _parse_coords_from_map_url(url: str) -> tuple[float | None, float | None]:
    query = parse_qs(urlparse(url).query)
    for param in ("daddr", "saddr", "q", "ll", "sll"):
        for val in query.get(param, []):
            match = _COORD_PAIR_PATTERN.search(val)
            if match:
                return float(match.group(1)), float(match.group(2))

    lat_m = _PB_LAT_PATTERN.search(url)
    lon_m = _PB_LON_PATTERN.search(url)
    if lat_m and lon_m:
        return float(lat_m.group(1)), float(lon_m.group(1))

    return None, None


def _extract_map_info(soup: BeautifulSoup) -> tuple[float | None, float | None, str | None]:
    candidates: list[str] = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if "maps.google" in href.lower() or "google.com/maps" in href.lower():
            candidates.append(href)
    for iframe in soup.find_all("iframe", src=True):
        src = iframe["src"].strip()
        if "maps.google" in src.lower() or "google.com/maps" in src.lower():
            candidates.append(src)

    for url in candidates:
        lat, lon = _parse_coords_from_map_url(url)
        if lat is not None and lon is not None:
            return lat, lon, url

    return None, None, (candidates[0] if candidates else None)


def parse_course_detail_html(html: str, index_row: dict[str, str]) -> dict:
    soup = BeautifulSoup(html, "lxml")
    fields = _extract_info_fields(soup)
    facilities = _extract_facilities(soup)
    latitude, longitude, map_url = _extract_map_info(soup)

    raw_count = (index_row.get("sub_course_count") or "").strip()
    sub_course_count = int(raw_count) if raw_count.isdigit() else None

    return {
        "course_id": (index_row.get("course_id") or "").strip(),
        "short_name": (index_row.get("short_name") or "").strip() or None,
        "full_name": (index_row.get("full_name") or "").strip() or None,
        "sub_course_count": sub_course_count,
        "owner_or_property": fields.get("mülk"),
        "region": fields.get("bölge") or (index_row.get("region") or "").strip() or None,
        "city": fields.get("şehir"),
        "address": fields.get("adres"),
        "postal_code": fields.get("posta kodu"),
        "latitude": latitude,
        "longitude": longitude,
        "map_url": map_url,
        "phone": fields.get("tel"),
        "fax": fields.get("faks"),
        "email": fields.get("e-posta"),
        "website": fields.get("web sayfası"),
        "opening_date": fields.get("açılış tarihi"),
        "facilities": facilities,
        "detail_url": (index_row.get("detail_url") or "").strip(),
    }


def _load_download_metadata() -> DatasetMetadata:
    if DOWNLOAD_METADATA_PATH.is_file():
        return read_metadata(DOWNLOAD_METADATA_PATH)
    return DatasetMetadata(source_id=SOURCE_ID, source_url=ALL_COURSES_URL)


def prepare() -> tuple[int, list[str]]:
    if not COURSES_INDEX_PATH.is_file():
        raise FileNotFoundError(
            f"{COURSES_INDEX_PATH} does not exist. Please run prepare_index.py first."
        )

    download_metadata = _load_download_metadata()
    records: list[dict] = []
    errors: list[str] = []

    with open(COURSES_INDEX_PATH, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            course_id = (row.get("course_id") or "").strip()
            html_path = course_detail_path(course_id)
            if not html_path.is_file():
                errors.append(
                    f"Missing detail HTML for course_id={course_id}: {html_path}"
                )
                continue

            try:
                html = html_path.read_bytes().decode("utf-8", errors="replace")
                records.append(parse_course_detail_html(html, row))
            except (OSError, ValueError) as e:
                errors.append(f"Error parsing '{html_path}': {e}")

    if not records:
        raise ValueError("No TGF golf course records were parsed from detail pages.")

    with open(PROCESSED_FILE_PATH, "w", encoding="utf-8") as out:
        out.writelines(
            json.dumps(record, ensure_ascii=False) + "\n" for record in records
        )

    processed_metadata = download_metadata.model_copy(
        update={"prepared_at": utc_now(), "records": {}}
    )
    write_metadata(PROCESSED_METADATA_PATH, processed_metadata)

    return len(records), errors


if __name__ == "__main__":
    print(f"Preparing TGF Golf Courses dataset to '{PROCESSED_FILE_PATH}'...")
    count, errors = prepare()
    for error in errors:
        print(error)
    print(f"Saved {count} records to '{PROCESSED_FILE_PATH}' ({len(errors)} error(s)).")
    print(f"Saved dataset metadata to '{PROCESSED_METADATA_PATH}'.")
