from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

from poi_acquisition.metadata import (
    DatasetMetadata,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR

SOURCE_ID = "ktb_kultur_portali"
BASE_URL = "https://www.kulturportali.gov.tr"
PLACES_LIST_URL = f"{BASE_URL}/turkiye/genel/gezilecekyer"
MAP_API_BASE = f"{BASE_URL}/harita/default.aspx"

SUBCATEGORY_LISTS: dict[str, str] = {
    "5": "GEZILECEK_YER_TURLERI-5",
    "22": "TURIZM_AKTIVITE_TURLERI-22",
    "3": "ETKINLIK_TURLERI-3",
}

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

DOWNLOADS_DIR = DATA_DIR / "generated" / "downloads"
PROVINCES_DIR = DOWNLOADS_DIR / "provinces"
PROVINCES_DIR.mkdir(parents=True, exist_ok=True)

PROVINCES_INDEX_PATH = DOWNLOADS_DIR / "provinces.json"
TOURISM_TYPES_PATH = DOWNLOADS_DIR / "tourism_types.json"
SUBCATEGORIES_PATH = DOWNLOADS_DIR / "subcategories.json"
DOWNLOAD_METADATA_PATH = DOWNLOADS_DIR / "ktb_kultur_portali.meta.json"


def province_json_path(province_id: str) -> Path:
    return PROVINCES_DIR / f"{province_id}.json"


def _write_json_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    try:
        temp_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


def _fetch_provinces_and_tourism_types(
    session: requests.Session,
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    response = session.get(PLACES_LIST_URL, timeout=30)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")

    ddl_il = soup.find("select", id=lambda x: bool(x and "ddlIl" in x))
    if ddl_il is None:
        raise ValueError("Could not find province dropdown 'ddlIl' on Kültür Portalı.")

    provinces = [
        {"id": str(opt["value"]).strip(), "name": opt.get_text(" ", strip=True)}
        for opt in ddl_il.find_all("option")
        if opt.get("value") and str(opt["value"]).strip() != "0"
    ]
    if not provinces:
        raise ValueError("No provinces were parsed from 'ddlIl'.")

    ddl_turizm = soup.find("select", id=lambda x: bool(x and "ddlTurizmTur" in x))
    tourism_types = (
        [
            {"code": str(opt["value"]).strip(), "name": opt.get_text(" ", strip=True)}
            for opt in ddl_turizm.find_all("option")
            if opt.get("value") and str(opt["value"]).strip() != "0"
        ]
        if ddl_turizm is not None
        else []
    )

    return provinces, tourism_types


def _post_page_method(
    session: requests.Session,
    method_name: str,
    payload: dict[str, Any],
) -> Any:
    response = session.post(
        f"{MAP_API_BASE}/{method_name}",
        json=payload,
        headers={"Content-Type": "application/json; charset=utf-8"},
        timeout=45,
    )
    response.raise_for_status()
    raw_d = response.json().get("d")
    if isinstance(raw_d, str):
        return json.loads(raw_d)
    return raw_d


def _fetch_subcategories(session: requests.Session) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = {}
    for table_code, list_name in SUBCATEGORY_LISTS.items():
        items = _post_page_method(
            session,
            "GetirAltKategoriler",
            {"listeAdi": list_name},
        )
        if not isinstance(items, list):
            raise TypeError(
                f"Expected JSON list for '{list_name}', got {type(items).__name__}."
            )
        result[table_code] = items
    return result


def fetch(force: bool = False, delay_seconds: float = 0.15) -> tuple[int, int]:
    """Download Kültür Portalı reference vocabularies and map data for all 81 provinces."""
    downloaded_provinces = 0
    skipped_provinces = 0

    with requests.Session() as session:
        session.headers.update({"User-Agent": USER_AGENT})

        if force or not PROVINCES_INDEX_PATH.is_file() or not TOURISM_TYPES_PATH.is_file():
            provinces, tourism_types = _fetch_provinces_and_tourism_types(session)
            _write_json_atomic(PROVINCES_INDEX_PATH, provinces)
            _write_json_atomic(TOURISM_TYPES_PATH, tourism_types)
        else:
            provinces = json.loads(PROVINCES_INDEX_PATH.read_text(encoding="utf-8"))

        if force or not SUBCATEGORIES_PATH.is_file():
            subcategories = _fetch_subcategories(session)
            _write_json_atomic(SUBCATEGORIES_PATH, subcategories)

        for prov in provinces:
            prov_id = prov["id"]
            target = province_json_path(prov_id)
            if not force and target.is_file():
                skipped_provinces += 1
                continue

            items = _post_page_method(
                session,
                "GetirSehirSehberi",
                {
                    "ilGenelBilgiId": prov_id,
                    "listeAdi": "",
                    "turKod": "",
                    "kelime": "",
                },
            )
            if not isinstance(items, list):
                raise TypeError(
                    f"Expected JSON list for province {prov_id}, got {type(items).__name__}."
                )
            _write_json_atomic(target, items)
            downloaded_provinces += 1
            if delay_seconds > 0:
                time.sleep(delay_seconds)

    if force or not DOWNLOAD_METADATA_PATH.is_file():
        write_metadata(
            DOWNLOAD_METADATA_PATH,
            DatasetMetadata(
                source_id=SOURCE_ID,
                source_url=PLACES_LIST_URL,
                retrieved_at=utc_now(),
            ),
        )

    return downloaded_provinces, skipped_provinces


if __name__ == "__main__":
    print(f"Fetching Türkiye Kültür Portalı (81 provinces) to '{DOWNLOADS_DIR}'...")
    downloaded, skipped = fetch()
    print(f"Done! Provinces downloaded: {downloaded}, skipped (existing): {skipped}.")
