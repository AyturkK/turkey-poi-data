from __future__ import annotations

from pathlib import Path

import requests

from poi_acquisition.metadata import (
    DatasetMetadata,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR

SOURCE_ID = "unesco_creative_cities"
PAGE_URL = (
    "https://www.unesco.org.tr/Pages/3001/2401/"
    "UNESCO-Yarat%C4%B1c%C4%B1-%C5%9Eehirler-A%C4%9F%C4%B1-Program%C4%B1"
)

USER_AGENT = "Mozilla/5.0 (compatible; TurkeyPOIDataCollector/1.0)"

DOWNLOADS_DIR = DATA_DIR / "generated" / "downloads"
DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)

PAGE_HTML_PATH = DOWNLOADS_DIR / "unesco_tr_creative_cities.html"
DOWNLOAD_METADATA_PATH = DOWNLOADS_DIR / "unesco_creative_cities.meta.json"


def _write_bytes_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    try:
        temp_path.write_bytes(data)
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


def fetch(force: bool = False) -> bool:
    """Download the Turkish National Commission for UNESCO Creative Cities HTML page."""
    was_downloaded = False
    if force or not PAGE_HTML_PATH.is_file():
        response = requests.get(
            PAGE_URL,
            headers={"User-Agent": USER_AGENT},
            timeout=30,
        )
        response.raise_for_status()
        _write_bytes_atomic(PAGE_HTML_PATH, response.content)
        was_downloaded = True

    if force or not DOWNLOAD_METADATA_PATH.is_file():
        write_metadata(
            DOWNLOAD_METADATA_PATH,
            DatasetMetadata(
                source_id=SOURCE_ID,
                source_url=PAGE_URL,
                retrieved_at=utc_now(),
            ),
        )

    return was_downloaded


if __name__ == "__main__":
    print(f"Fetching UNESCO Creative Cities page to '{PAGE_HTML_PATH}'...")
    downloaded = fetch()
    status = "downloaded" if downloaded else "skipped (existing)"
    print(f"Done! ({status})")
