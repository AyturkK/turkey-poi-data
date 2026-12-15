import csv
import json
import re
from urllib.parse import parse_qs, unquote, urljoin, urlparse

from bs4 import BeautifulSoup

from poi_acquisition.metadata import (
    DatasetMetadata,
    infer_retrieved_at,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR
from .fetch import ABOUT_HTML_PATH, ABOUT_URL, BASE_URL
from .fetch_details import cave_detail_path
from .prepare_index import CAVES_INDEX_PATH

PROCESSED_DATA_DIR = DATA_DIR / "generated" / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)

CAVES_OUTPUT_PATH = PROCESSED_DATA_DIR / "caves.jsonl"
CONCEPTS_OUTPUT_PATH = PROCESSED_DATA_DIR / "concepts.jsonl"

_DIR_COORDS_PATTERN = re.compile(
    r"/maps/dir//\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)"
)
_QUERY_COORDS_PATTERN = re.compile(r"(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)")
_PB_LAT_PATTERN = re.compile(r"!3d(-?\d+(?:\.\d+)?)")
_PB_LON_PATTERN = re.compile(r"!2d(-?\d+(?:\.\d+)?)")


def _clean_text(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


def _extract_metadata_table(soup: BeautifulSoup) -> dict[str, str]:
    """Extract key-value rows from the cave metadata table (ignoring cookie tables)."""
    table = soup.find("table", class_="table-responsive")
    if table is None:
        return {}

    meta: dict[str, str] = {}
    for tr in table.find_all("tr"):
        cells = [_clean_text(td.get_text(" ", strip=True)) for td in tr.find_all("td")]
        if len(cells) >= 3 and cells[0]:
            meta[cells[0]] = cells[2]
        elif len(cells) == 2 and cells[0]:
            meta[cells[0]] = cells[1]
    return meta


def _split_province_district(raw_location: str | None) -> tuple[str | None, str | None]:
    if not raw_location:
        return None, None
    parts = [p.strip() for p in raw_location.split("-", 1)]
    province = parts[0] or None
    district = parts[1] if len(parts) > 1 and parts[1] else None
    return province, district


def _extract_map_info(
    soup: BeautifulSoup,
) -> tuple[float | None, float | None, str | None, str | None]:
    """Extract coordinates from the exact pin directions link first, then iframe embed."""
    directions_url: str | None = None
    embed_url: str | None = None
    lat: float | None = None
    lon: float | None = None

    for a in soup.find_all("a", href=True):
        decoded = unquote(a["href"].strip()).strip("\"'")
        if "google.com/maps" in decoded and "/maps/dir/" in decoded:
            directions_url = decoded
            match = _DIR_COORDS_PATTERN.search(decoded)
            if match:
                lat, lon = float(match.group(1)), float(match.group(2))
            break

    konum_tab = soup.find(id="konum")
    iframe = konum_tab.find("iframe", src=True) if konum_tab else None
    if iframe is not None:
        embed_url = iframe["src"].strip().strip("\"'")
        if lat is None or lon is None:
            query = parse_qs(urlparse(embed_url).query)
            q_vals = query.get("q", [])
            if q_vals:
                q_match = _QUERY_COORDS_PATTERN.search(q_vals[0])
                if q_match:
                    lat, lon = float(q_match.group(1)), float(q_match.group(2))
            if lat is None or lon is None:
                lat_m = _PB_LAT_PATTERN.search(embed_url)
                lon_m = _PB_LON_PATTERN.search(embed_url)
                if lat_m and lon_m:
                    lat, lon = float(lat_m.group(1)), float(lon_m.group(1))

    return lat, lon, directions_url, embed_url


def _extract_description(soup: BeautifulSoup, cave_name: str) -> str | None:
    story_tab = soup.find(id="agac_hikayesi")
    if story_tab is None:
        return None

    paragraphs: list[str] = []
    for el in story_tab.find_all(["p", "div", "li"]):
        if el.name == "div" and el.find(["p", "div", "ul", "ol", "h1", "h2", "h3", "h4"]):
            continue
        text = _clean_text(el.get_text(" ", strip=True))
        if not text:
            continue
        if not paragraphs or paragraphs[-1] != text:
            paragraphs.append(text)

    if not paragraphs:
        fallback = _clean_text(story_tab.get_text(" ", strip=True))
        if fallback and fallback.lower() != cave_name.lower():
            return fallback
        return None

    # Drop leading title-only paragraph if it duplicates cave_name.
    if paragraphs and paragraphs[0].lower() == cave_name.lower():
        paragraphs = paragraphs[1:]

    return "\n\n".join(paragraphs) if paragraphs else None


def _extract_images(soup: BeautifulSoup) -> list[str]:
    photos_tab = soup.find(id="fotograflar")
    if photos_tab is None:
        return []

    urls: list[str] = []
    seen: set[str] = set()
    for a in photos_tab.find_all("a", href=True):
        url = urljoin(BASE_URL, a["href"].strip())
        if url and url not in seen:
            seen.add(url)
            urls.append(url)
    return urls


def parse_cave_detail_html(html: str, index_row: dict[str, str]) -> dict:
    soup = BeautifulSoup(html, "lxml")
    meta = _extract_metadata_table(soup)

    cave_name = meta.get("Mağara Adı") or _clean_text(index_row.get("cave_name", ""))
    province, district = _split_province_district(meta.get("Bulunduğu İl / İlçe"))
    if province is None:
        province = (index_row.get("province_card") or "").strip() or None

    latitude, longitude, map_directions_url, map_embed_url = _extract_map_info(soup)
    description = _extract_description(soup, cave_name)
    image_urls = _extract_images(soup)

    thumbnail_url = (index_row.get("thumbnail_url") or "").strip() or None

    return {
        "cave_id": int(index_row["cave_id"]),
        "slug": (index_row.get("slug") or "").strip(),
        "cave_name": cave_name,
        "province": province,
        "district": district,
        "latitude": latitude,
        "longitude": longitude,
        "map_directions_url": map_directions_url,
        "map_embed_url": map_embed_url,
        "description": description,
        "thumbnail_url": thumbnail_url,
        "image_urls": image_urls,
        "detail_url": (index_row.get("detail_url") or "").strip(),
    }


def prepare_caves() -> tuple[int, list[str]]:
    if not CAVES_INDEX_PATH.is_file():
        raise FileNotFoundError(
            f"{CAVES_INDEX_PATH} does not exist. Please run prepare_index.py first."
        )

    records: list[dict] = []
    errors: list[str] = []

    with open(CAVES_INDEX_PATH, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            cave_id = (row.get("cave_id") or "").strip()
            slug = (row.get("slug") or "").strip()
            html_path = cave_detail_path(slug, cave_id)
            if not html_path.is_file():
                errors.append(
                    f"Missing detail HTML for cave_id={cave_id}: {html_path}"
                )
                continue

            try:
                html = html_path.read_text(encoding="utf-8")
                records.append(parse_cave_detail_html(html, row))
            except (OSError, ValueError) as e:
                errors.append(f"Error parsing '{html_path}': {e}")

    if not records:
        raise ValueError("No CSB cave records were parsed from detail pages.")

    with open(CAVES_OUTPUT_PATH, "w", encoding="utf-8") as out:
        out.writelines(
            json.dumps(record, ensure_ascii=False) + "\n" for record in records
        )

    return len(records), errors


def prepare_concepts() -> int:
    if not ABOUT_HTML_PATH.is_file():
        raise FileNotFoundError(
            f"{ABOUT_HTML_PATH} does not exist. Please run fetch.py first."
        )

    soup = BeautifulSoup(ABOUT_HTML_PATH.read_text(encoding="utf-8"), "lxml")
    paragraphs: list[str] = []
    headings = soup.find_all(
        lambda tag: tag.name in ("h1", "h2", "h3", "h4")
        and _clean_text(tag.get_text(" ", strip=True)).lower() == "proje hakkında"
    )
    for heading_el in headings:
        container = heading_el.parent
        if container is None:
            continue
        candidate = [
            text
            for p in container.find_all("p")
            if len(text := _clean_text(p.get_text(" ", strip=True))) > 20
        ]
        if candidate:
            paragraphs = candidate
            break

    if not paragraphs:
        raise ValueError("Could not extract concept paragraphs from proje_hakkinda.html.")

    record = {
        "record_type": "concept",
        "concept_id": "csb_caves_geotourism_overview",
        "concept_name": "Karstik Şekiller, Mağaralar ve Jeo-Turizm (ÇŞİDB Proje Hakkında)",
        "source_url": ABOUT_URL,
        "text": "\n\n".join(paragraphs),
    }

    with open(CONCEPTS_OUTPUT_PATH, "w", encoding="utf-8") as out:
        out.write(json.dumps(record, ensure_ascii=False) + "\n")

    return 1


def prepare() -> tuple[int, int, list[str]]:
    caves_count, errors = prepare_caves()
    concepts_count = prepare_concepts()
    meta_path = PROCESSED_DATA_DIR / "caves.meta.json"
    write_metadata(
        meta_path,
        DatasetMetadata(
            source_id="csb_caves",
            source_url=ABOUT_URL,
            retrieved_at=infer_retrieved_at(
                (DATA_DIR / "generated" / "downloads").rglob("*")
            ),
            prepared_at=utc_now(),
        ),
    )
    return caves_count, concepts_count, errors


if __name__ == "__main__":
    print(f"Preparing CSB Caves datasets to '{PROCESSED_DATA_DIR}'...")
    caves_count, concepts_count, errors = prepare()
    for error in errors:
        print(error)
    print(
        f"Saved {caves_count} caves to '{CAVES_OUTPUT_PATH}' ({len(errors)} error(s))."
    )
    print(f"Saved {concepts_count} concept record(s) to '{CONCEPTS_OUTPUT_PATH}'.")
