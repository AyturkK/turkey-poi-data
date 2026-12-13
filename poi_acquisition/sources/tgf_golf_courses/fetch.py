from __future__ import annotations

from pathlib import Path

import requests

from poi_acquisition.metadata import (
    DatasetMetadata,
    parse_http_datetime,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR

SOURCE_ID = "tgf_golf_courses"
# Embedded officially on https://www.tgf.org.tr/tr/golf-sahalari
TGF_COURSES_PAGE_URL = "https://www.tgf.org.tr/tr/golf-sahalari"
DATAGOLF_BASE_URL = "https://scoring-tr.datagolf.pt/scripts/"
ALL_COURSES_URL = f"{DATAGOLF_BASE_URL}all_courses.asp?club=ALL&ack=6V35FTY88F&lang=tr"

USER_AGENT = "Mozilla/5.0 (compatible; TurkeyPOIDataCollector/1.0)"
DEFAULT_HEADERS = {
    "User-Agent": USER_AGENT,
    "Referer": "https://www.tgf.org.tr/",
}

DOWNLOADS_DIR = DATA_DIR / "generated" / "downloads"
DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
DOWNLOADED_INDEX_PATH = DOWNLOADS_DIR / "all_courses.html"
DOWNLOAD_METADATA_PATH = DOWNLOADS_DIR / "all_courses.meta.json"


def download_html(
    session: requests.Session,
    url: str,
    file_path: Path,
    force: bool = False,
) -> requests.Response | None:
    """Download an HTML page and save raw bytes atomically.

    Returns the HTTP response when downloaded, or None when skipped.
    """
    if not force and file_path.is_file():
        return None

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

    return response


def fetch(force: bool = False) -> bool:
    """Download the official TGF DataGolf national courses list and save metadata."""
    if not force and DOWNLOADED_INDEX_PATH.is_file() and DOWNLOAD_METADATA_PATH.is_file():
        return False

    with requests.Session() as session:
        session.headers.update(DEFAULT_HEADERS)
        response = download_html(
            session, ALL_COURSES_URL, DOWNLOADED_INDEX_PATH, force=True
        )
        if response is None:
            return False

        retrieved_at = utc_now()
        dataset_updated_at = parse_http_datetime(response.headers.get("Last-Modified"))
        dataset_updated_at_source = (
            "http_last_modified" if dataset_updated_at is not None else None
        )

        metadata = DatasetMetadata(
            source_id=SOURCE_ID,
            source_url=ALL_COURSES_URL,
            retrieved_at=retrieved_at,
            dataset_updated_at=dataset_updated_at,
            dataset_updated_at_source=dataset_updated_at_source,
        )
        write_metadata(DOWNLOAD_METADATA_PATH, metadata)

    return True


if __name__ == "__main__":
    print(f"Fetching TGF Golf Courses index to '{DOWNLOADED_INDEX_PATH}'...")
    was_downloaded = fetch()
    status = "downloaded" if was_downloaded else "skipped (existing)"
    print(f"Done! Status: {status}.")
