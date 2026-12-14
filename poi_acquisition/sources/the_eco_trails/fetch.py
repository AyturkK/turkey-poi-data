from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import requests

from poi_acquisition.metadata import (
    DatasetMetadata,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR

SOURCE_ID = "the_eco_trails"
BASE_URL = "https://theecotrails.com.tr"
HUB_URL = f"{BASE_URL}/bisiklet-ve-yuruyus-ekoloji-rotalari/"
WP_API_BASE = f"{BASE_URL}/wp-json/wp/v2"

HIKING_GPX_URL = (
    f"{BASE_URL}/The%20ECO%20Trails%20Y%C3%9CR%C3%9CY%C3%9C%C5%9E"
    "%20(hiking)%20-%20v.6.5%20(211125).gpx"
)
CYCLING_GPX_URL = (
    f"{BASE_URL}/The_ECO_Trails_B%C4%B0S%C4%B0KLET_(cycling)_-_v.6.0_(060121).gpx"
)

# Regional and conceptual WordPress pages: Proje, Doğal Varlıklar, Ekosistem, Kültür, Arkeoloji.
CONCEPT_PAGE_IDS: tuple[int, ...] = (3143, 3171, 22, 2913, 2900)

USER_AGENT = "Mozilla/5.0 (compatible; TurkeyPOIDataCollector/1.0)"

DOWNLOADS_DIR = DATA_DIR / "generated" / "downloads"
DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)

ROUTES_JSON_PATH = DOWNLOADS_DIR / "cmmrm_routes.json"
CONCEPT_PAGES_JSON_PATH = DOWNLOADS_DIR / "concept_pages.json"
HIKING_GPX_PATH = DOWNLOADS_DIR / "hiking.gpx"
CYCLING_GPX_PATH = DOWNLOADS_DIR / "cycling.gpx"
DOWNLOAD_METADATA_PATH = DOWNLOADS_DIR / "the_eco_trails.meta.json"


def _write_bytes_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    try:
        temp_path.write_bytes(data)
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


def _write_json_atomic(path: Path, payload: Any) -> None:
    encoded = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    _write_bytes_atomic(path, encoded)


def _fetch_all_wp_routes(
    session: requests.Session,
    delay_seconds: float,
) -> list[dict[str, Any]]:
    routes: list[dict[str, Any]] = []
    page = 1
    while True:
        response = session.get(
            f"{WP_API_BASE}/cmmrm_route",
            params={"per_page": 100, "page": page},
            timeout=30,
        )
        response.raise_for_status()
        batch = response.json()
        if not isinstance(batch, list):
            raise TypeError(
                f"Expected JSON list from cmmrm_route API page {page}, got {type(batch).__name__}."
            )
        routes.extend(batch)
        total_pages = int(response.headers.get("X-WP-TotalPages", "1"))
        if page >= total_pages:
            break
        page += 1
        if delay_seconds > 0:
            time.sleep(delay_seconds)
    return routes


def _fetch_concept_pages(session: requests.Session) -> list[dict[str, Any]]:
    ids_param = ",".join(str(page_id) for page_id in CONCEPT_PAGE_IDS)
    response = session.get(
        f"{WP_API_BASE}/pages",
        params={"include": ids_param, "per_page": len(CONCEPT_PAGE_IDS)},
        timeout=30,
    )
    response.raise_for_status()
    pages = response.json()
    if not isinstance(pages, list):
        raise TypeError(
            f"Expected JSON list from WP pages API, got {type(pages).__name__}."
        )
    return pages


def _download_binary(
    session: requests.Session,
    url: str,
    file_path: Path,
    force: bool,
) -> bool:
    if not force and file_path.is_file():
        return False
    response = session.get(url, timeout=60)
    response.raise_for_status()
    _write_bytes_atomic(file_path, response.content)
    return True


def fetch(force: bool = False, delay_seconds: float = 0.15) -> dict[str, bool]:
    """Download EcoTrails WordPress route metadata, concept pages, and GPX tracks."""
    results: dict[str, bool] = {}

    with requests.Session() as session:
        session.headers.update({"User-Agent": USER_AGENT})

        if force or not ROUTES_JSON_PATH.is_file():
            routes = _fetch_all_wp_routes(session, delay_seconds=delay_seconds)
            _write_json_atomic(ROUTES_JSON_PATH, routes)
            results["cmmrm_routes"] = True
        else:
            results["cmmrm_routes"] = False

        if force or not CONCEPT_PAGES_JSON_PATH.is_file():
            pages = _fetch_concept_pages(session)
            _write_json_atomic(CONCEPT_PAGES_JSON_PATH, pages)
            results["concept_pages"] = True
        else:
            results["concept_pages"] = False

        results["hiking_gpx"] = _download_binary(
            session, HIKING_GPX_URL, HIKING_GPX_PATH, force=force
        )
        if results["hiking_gpx"] and delay_seconds > 0:
            time.sleep(delay_seconds)

        results["cycling_gpx"] = _download_binary(
            session, CYCLING_GPX_URL, CYCLING_GPX_PATH, force=force
        )

    if force or not DOWNLOAD_METADATA_PATH.is_file():
        write_metadata(
            DOWNLOAD_METADATA_PATH,
            DatasetMetadata(
                source_id=SOURCE_ID,
                source_url=HUB_URL,
                retrieved_at=utc_now(),
            ),
        )

    return results


if __name__ == "__main__":
    print(f"Fetching The Eco Trails data to '{DOWNLOADS_DIR}'...")
    status_map = fetch()
    for key, downloaded in status_map.items():
        status = "downloaded" if downloaded else "skipped (existing)"
        print(f"  {key}: {status}")
    print("Done!")
