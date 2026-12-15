from __future__ import annotations

from pathlib import Path

import requests

from poi_acquisition.metadata import (
    DatasetMetadata,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR

SOURCE_ID = "ktb_tourism_facilities"
PAGE_URL = "https://www.ktb.gov.tr/genel/searchhotelgenel.aspx?lang=tr"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

DOWNLOADS_DIR = DATA_DIR / "generated" / "downloads"
DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)

PAGE_HTML_PATH = DOWNLOADS_DIR / "searchhotelgenel.html"
DOWNLOAD_METADATA_PATH = DOWNLOADS_DIR / "ktb_tourism_facilities.meta.json"


def _write_bytes_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    try:
        temp_path.write_bytes(data)
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


def fetch(force: bool = False) -> bool:
    """Download the KTB tourism-certified facilities search page containing embedded JSON."""
    was_downloaded = False
    if force or not PAGE_HTML_PATH.is_file():
        response = requests.get(
            PAGE_URL,
            headers={"User-Agent": USER_AGENT},
            timeout=60,
        )
        response.raise_for_status()
        if "jsondata" not in response.text:
            raise ValueError(
                f"Expected embedded 'jsondata' payload in {PAGE_URL}, but it was not found."
            )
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
    print(f"Fetching KTB tourism facilities page to '{PAGE_HTML_PATH}'...")
    downloaded = fetch()
    status = "downloaded" if downloaded else "skipped (existing)"
    print(f"Done! ({status})")
