from __future__ import annotations

import json
import time
from pathlib import Path
from urllib.parse import quote

import requests

from poi_acquisition.metadata import (
    DatasetMetadata,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR

SOURCE_ID = "turkpatent_geographical_indications"
BASE_URL = "https://ci.turkpatent.gov.tr"
DATABASE_PAGE_URL = f"{BASE_URL}/veri-tabani"
SIGNS_API_URL = f"{BASE_URL}/api/public/signs"
CI_CONCEPT_URL = f"{BASE_URL}/sayfa/{quote('coğrafi-işaret-nedir')}"
GUA_CONCEPT_URL = f"{BASE_URL}/sayfa/{quote('geleneksel-ürün-adı-nedir')}"

PAGE_SIZE = 100
USER_AGENT = "Mozilla/5.0 (compatible; TurkeyPOIDataCollector/1.0)"

DOWNLOADS_DIR = DATA_DIR / "generated" / "downloads"
PAGES_DIR = DOWNLOADS_DIR / "pages"
PAGES_DIR.mkdir(parents=True, exist_ok=True)

CI_CONCEPT_HTML_PATH = PAGES_DIR / "cografi_isaret_nedir.html"
GUA_CONCEPT_HTML_PATH = PAGES_DIR / "geleneksel_urun_adi_nedir.html"
DOWNLOAD_METADATA_PATH = DOWNLOADS_DIR / "turkpatent.meta.json"


def signs_page_path(page_index: int) -> Path:
    return PAGES_DIR / f"signs_page_{page_index:02d}.json"


def _write_bytes_atomically(file_path: Path, content: bytes) -> None:
    file_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = file_path.with_suffix(file_path.suffix + ".tmp")
    try:
        temp_path.write_bytes(content)
        temp_path.replace(file_path)
    finally:
        temp_path.unlink(missing_ok=True)


def _fetch_html(
    session: requests.Session,
    url: str,
    file_path: Path,
    force: bool,
) -> bool:
    if not force and file_path.is_file():
        return False
    response = session.get(url, timeout=30)
    response.raise_for_status()
    _write_bytes_atomically(file_path, response.content)
    return True


def _fetch_signs_page(
    session: requests.Session,
    page_index: int,
    force: bool,
) -> tuple[dict, bool]:
    page_path = signs_page_path(page_index)
    if not force and page_path.is_file():
        return json.loads(page_path.read_text(encoding="utf-8")), False

    response = session.get(
        SIGNS_API_URL,
        params={
            "includeApplications": "true",
            "page": page_index,
            "size": PAGE_SIZE,
        },
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or "items" not in payload:
        raise ValueError(f"Unexpected JSON payload from {SIGNS_API_URL} page={page_index}")

    _write_bytes_atomically(
        page_path,
        (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
    )
    return payload, True


def fetch(
    force: bool = False,
    delay_seconds: float = 0.1,
) -> tuple[int, int, int]:
    """Download all paginated TÜRKPATENT GI JSON pages and concept HTML pages.

    Returns (total_pages, downloaded_pages, skipped_pages).
    """
    downloaded_pages = 0
    skipped_pages = 0

    with requests.Session() as session:
        session.headers.update({"User-Agent": USER_AGENT})

        _fetch_html(session, CI_CONCEPT_URL, CI_CONCEPT_HTML_PATH, force=force)
        _fetch_html(session, GUA_CONCEPT_URL, GUA_CONCEPT_HTML_PATH, force=force)

        first_payload, was_downloaded = _fetch_signs_page(session, 0, force=force)
        if was_downloaded:
            downloaded_pages += 1
        else:
            skipped_pages += 1

        total_pages = int(first_payload.get("totalPages") or 1)

        for page_idx in range(1, total_pages):
            _, was_downloaded = _fetch_signs_page(session, page_idx, force=force)
            if was_downloaded:
                downloaded_pages += 1
                if delay_seconds > 0:
                    time.sleep(delay_seconds)
            else:
                skipped_pages += 1

    if force or not DOWNLOAD_METADATA_PATH.is_file():
        write_metadata(
            DOWNLOAD_METADATA_PATH,
            DatasetMetadata(
                source_id=SOURCE_ID,
                source_url=DATABASE_PAGE_URL,
                retrieved_at=utc_now(),
            ),
        )

    return total_pages, downloaded_pages, skipped_pages


if __name__ == "__main__":
    print(
        f"Fetching TÜRKPATENT Geographical Indications pages to '{PAGES_DIR}'..."
    )
    total_pages, downloaded, skipped = fetch()
    print(
        f"Done! API pages: {total_pages} (downloaded: {downloaded}, skipped: {skipped})."
    )
