from __future__ import annotations

import time
from pathlib import Path

import requests

from poi_acquisition.metadata import (
    DatasetMetadata,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR

SOURCE_ID = "goturkiye_diving_spots"
HUB_URL = "https://goturkiye.com/tr/diving"
PAGE_URLS: dict[str, str] = {
    "diving_hub": HUB_URL,
    "mediterranean": "https://goturkiye.com/tr/diving/mediterranean",
    "aegean": "https://goturkiye.com/tr/diving/aegean",
    "canakkale": "https://goturkiye.com/tr/diving/canakkale",
    "press_release": (
        "https://goturkiye.com/tr/branding/basin-bultenleri/"
        "turkiyenin-en-guzel-dalis-rotalari"
    ),
}

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

DOWNLOADS_DIR = DATA_DIR / "generated" / "downloads"
PAGES_DIR = DOWNLOADS_DIR / "pages"
PAGES_DIR.mkdir(parents=True, exist_ok=True)
DOWNLOAD_METADATA_PATH = DOWNLOADS_DIR / "goturkiye_diving_spots.meta.json"


def page_html_path(page_key: str) -> Path:
    return PAGES_DIR / f"{page_key}.html"


def _download_html(
    session: requests.Session,
    url: str,
    file_path: Path,
    force: bool = False,
) -> bool:
    if not force and file_path.is_file():
        return False

    response = session.get(url, timeout=30)
    response.raise_for_status()

    content_type = response.headers.get("Content-Type", "")
    if "text/html" not in content_type.lower():
        raise ValueError(f"Expected HTML from {url}, got {content_type!r}")

    file_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = file_path.with_suffix(file_path.suffix + ".tmp")
    try:
        temp_path.write_bytes(response.content)
        temp_path.replace(file_path)
    finally:
        temp_path.unlink(missing_ok=True)

    return True


def fetch(force: bool = False, delay_seconds: float = 0.15) -> dict[str, bool]:
    """Download all GoTürkiye diving hub, regional, and press-release HTML pages."""
    results: dict[str, bool] = {}

    with requests.Session() as session:
        session.headers.update({"User-Agent": USER_AGENT})
        for key, url in PAGE_URLS.items():
            was_downloaded = _download_html(
                session, url, page_html_path(key), force=force
            )
            results[key] = was_downloaded
            if was_downloaded and delay_seconds > 0:
                time.sleep(delay_seconds)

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
    print(f"Fetching GoTürkiye diving pages to '{PAGES_DIR}'...")
    results = fetch()
    for key, downloaded in results.items():
        status = "downloaded" if downloaded else "skipped (existing)"
        print(f"  {key}: {status}")
    print("Done!")
