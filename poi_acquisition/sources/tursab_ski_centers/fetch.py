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

SOURCE_ID = "tursab_ski_centers"
PAGE_URL = "https://www.tursab.org.tr/istatistikler-icerik/dagcilik-ve-kayak"
USER_AGENT = "Mozilla/5.0 (compatible; TurkeyPOIDataCollector/1.0)"

DOWNLOADS_DIR = DATA_DIR / "generated" / "downloads"
DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
DOWNLOADED_FILE_PATH = DOWNLOADS_DIR / "dagcilik_ve_kayak.html"
DOWNLOAD_METADATA_PATH = DOWNLOADS_DIR / "dagcilik_ve_kayak.meta.json"


def download_html(
    session: requests.Session,
    url: str,
    file_path: Path,
    metadata_path: Path,
    *,
    source_id: str,
    force: bool = False,
) -> bool:
    """Download an HTML page atomically and save its acquisition metadata."""
    if not force and file_path.is_file() and metadata_path.is_file():
        return False

    response = session.get(url, timeout=30)
    response.raise_for_status()

    content_type = response.headers.get("Content-Type", "")
    if "text/html" not in content_type.lower():
        raise ValueError(f"Expected HTML from {url}, got {content_type!r}")

    retrieved_at = utc_now()
    dataset_updated_at = parse_http_datetime(response.headers.get("Last-Modified"))
    dataset_updated_at_source = (
        "http_last_modified" if dataset_updated_at is not None else None
    )

    file_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = file_path.with_suffix(file_path.suffix + ".tmp")

    try:
        temp_path.write_bytes(response.content)
        temp_path.replace(file_path)
    finally:
        temp_path.unlink(missing_ok=True)

    metadata = DatasetMetadata(
        source_id=source_id,
        source_url=url,
        retrieved_at=retrieved_at,
        dataset_updated_at=dataset_updated_at,
        dataset_updated_at_source=dataset_updated_at_source,
    )
    write_metadata(metadata_path, metadata)

    return True


def fetch(force: bool = False) -> bool:
    """Download the TÜRSAB mountaineering and ski centers statistics page."""
    with requests.Session() as session:
        session.headers.update({"User-Agent": USER_AGENT})
        return download_html(
            session,
            PAGE_URL,
            DOWNLOADED_FILE_PATH,
            DOWNLOAD_METADATA_PATH,
            source_id=SOURCE_ID,
            force=force,
        )


if __name__ == "__main__":
    print(f"Fetching TÜRSAB ski centers page to '{DOWNLOADED_FILE_PATH}'...")
    was_downloaded = fetch()
    status = "downloaded" if was_downloaded else "skipped (existing)"
    print(f"Done! Status: {status}.")
