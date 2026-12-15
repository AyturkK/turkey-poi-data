import csv
import json
import re
from urllib.parse import parse_qs, urljoin, urlparse

from bs4 import BeautifulSoup, Tag

from poi_acquisition.metadata import (
    DatasetMetadata,
    infer_retrieved_at,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR
from .fetch import BASE_URL
from .fetch_details import detail_file_path
from .prepare_index import INDEX_FILE_PATH

PROCESSED_DATA_DIR = DATA_DIR / "generated" / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
PROCESSED_FILE_PATH = PROCESSED_DATA_DIR / "forest_parks.jsonl"

_COORD_PAIR_PATTERN = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")


def _clean_text(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


def _extract_feature_list(place_div: Tag, heading_id: str) -> list[str]:
    heading = place_div.find(id=heading_id)
    if heading is None:
        return []

    container = heading.find_next_sibling("div")
    if container is None:
        return []

    items: list[str] = []
    for feature in container.find_all("div", class_="feature-item"):
        label_tag = feature.find("span")
        text = _clean_text(label_tag.get_text(" ", strip=True)) if label_tag else ""
        if text:
            items.append(text)
    return items


def _extract_description(place_div: Tag) -> str | None:
    heading = place_div.find(id="hakkinda")
    if heading is None:
        return None

    detail_div = heading.find_next_sibling("div", class_="detail")
    if detail_div is None:
        return None

    text = _clean_text(detail_div.get_text(" ", strip=True))
    return text or None


def _extract_coordinates(place_div: Tag) -> tuple[float | None, float | None, str | None]:
    heading = place_div.find(id="harita")
    if heading is None:
        return None, None, None

    container = heading.find_next_sibling("div")
    iframe = container.find("iframe", src=True) if container else None
    if iframe is None:
        return None, None, None

    embed_url = iframe["src"].strip()
    query = parse_qs(urlparse(embed_url).query)
    q_values = query.get("q", [])
    if not q_values:
        return None, None, embed_url

    match = _COORD_PAIR_PATTERN.match(q_values[0])
    if not match:
        return None, None, embed_url

    return float(match.group(1)), float(match.group(2)), embed_url


def _extract_contact_info(place_div: Tag) -> dict[str, str | None]:
    contact: dict[str, str | None] = {
        "address": None,
        "phone": None,
        "email": None,
    }
    label_map = {
        "adres": "address",
        "telefon": "phone",
        "e-posta": "email",
    }

    heading = place_div.find(id="iletisim-bilgileri")
    if heading is None:
        return contact

    for sibling in heading.find_next_siblings():
        if not isinstance(sibling, Tag):
            continue
        if sibling.name in ("h2", "h3", "h4"):
            break
        if "place-contact-item" not in (sibling.get("class") or []):
            continue

        label_tag = sibling.find("strong")
        value_tag = sibling.find("span")
        if label_tag is None or value_tag is None:
            continue

        label = _clean_text(label_tag.get_text(" ", strip=True)).lower()
        value = _clean_text(value_tag.get_text(" ", strip=True))
        key = label_map.get(label)
        if key and value:
            contact[key] = value

    return contact


def _extract_image_urls(place_div: Tag) -> list[str]:
    gallery = place_div.find("div", class_="place-medias")
    if gallery is None:
        return []

    urls: list[str] = []
    seen: set[str] = set()
    for a in gallery.find_all("a", href=True):
        url = urljoin(BASE_URL, a["href"].strip())
        if url and url not in seen:
            seen.add(url)
            urls.append(url)
    return urls


def parse_detail_html(html: str, index_row: dict[str, str]) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    h1 = soup.find("h1")
    park_name = (
        _clean_text(h1.get_text(" ", strip=True))
        if h1 is not None
        else _clean_text(index_row.get("park_name", ""))
    )

    place_div = soup.find("div", id="place")
    if place_div is None:
        raise ValueError(f"Could not find '<div id=\"place\">' for slug '{index_row.get('slug')}'.")

    description = _extract_description(place_div)
    features = _extract_feature_list(place_div, "ozellikler")
    activities = _extract_feature_list(place_div, "aktiviteler")
    latitude, longitude, map_embed_url = _extract_coordinates(place_div)
    contact = _extract_contact_info(place_div)
    image_urls = _extract_image_urls(place_div)

    raw_park_id = (index_row.get("park_id") or "").strip()
    park_id = int(raw_park_id) if raw_park_id.isdigit() else None

    thumbnail_url = (index_row.get("thumbnail_url") or "").strip() or None

    return {
        "park_id": park_id,
        "slug": (index_row.get("slug") or "").strip(),
        "park_name": park_name,
        "description": description,
        "features": features,
        "activities": activities,
        "latitude": latitude,
        "longitude": longitude,
        "map_embed_url": map_embed_url,
        "address": contact["address"],
        "phone": contact["phone"],
        "email": contact["email"],
        "thumbnail_url": thumbnail_url,
        "image_urls": image_urls,
        "detail_url": (index_row.get("detail_url") or "").strip(),
    }


def prepare() -> tuple[int, list[str]]:
    if not INDEX_FILE_PATH.is_file():
        raise FileNotFoundError(
            f"{INDEX_FILE_PATH} does not exist. Please run prepare_index.py first."
        )

    records: list[dict] = []
    errors: list[str] = []

    with open(INDEX_FILE_PATH, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            slug = (row.get("slug") or "").strip()
            html_path = detail_file_path(slug)
            if not html_path.is_file():
                errors.append(f"Missing detail HTML for slug '{slug}': {html_path}")
                continue

            try:
                html = html_path.read_text(encoding="utf-8")
                records.append(parse_detail_html(html, row))
            except (OSError, ValueError) as e:
                errors.append(f"Error parsing '{html_path}': {e}")

    if not records:
        raise ValueError("No OGM Forest Park records were parsed from detail pages.")

    with open(PROCESSED_FILE_PATH, "w", encoding="utf-8") as out:
        out.writelines(json.dumps(record, ensure_ascii=False) + "\n" for record in records)

    meta_path = PROCESSED_FILE_PATH.with_name("forest_parks.meta.json")
    write_metadata(
        meta_path,
        DatasetMetadata(
            source_id="ogm_forest_parks",
            source_url="https://benimormanim.ogm.gov.tr/orman-parklari",
            retrieved_at=infer_retrieved_at(
                (DATA_DIR / "generated" / "downloads").rglob("*")
            ),
            prepared_at=utc_now(),
        ),
    )

    return len(records), errors


if __name__ == "__main__":
    print(f"Preparing OGM Forest Parks dataset to '{PROCESSED_FILE_PATH}'...")
    count, errors = prepare()
    for error in errors:
        print(error)
    print(f"Saved {count} records to '{PROCESSED_FILE_PATH}' ({len(errors)} error(s)).")
