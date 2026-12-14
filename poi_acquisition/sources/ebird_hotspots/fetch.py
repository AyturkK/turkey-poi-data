from __future__ import annotations

import os
from pathlib import Path

import requests
from dotenv import load_dotenv

from poi_acquisition.metadata import (
    DatasetMetadata,
    parse_http_datetime,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR

SOURCE_ID = "ebird_hotspots"
REGION_CODE = "TR"
API_URL = f"https://api.ebird.org/v2/ref/hotspot/{REGION_CODE}?fmt=csv"
API_KEY_ENV_VAR = "EBIRD_API_KEY"
USER_AGENT = "Mozilla/5.0 (compatible; TurkeyPOIDataCollector/1.0)"

DOWNLOADS_DIR = DATA_DIR / "generated" / "downloads"
DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
DOWNLOADED_FILE_PATH = DOWNLOADS_DIR / f"{REGION_CODE}.csv"
DOWNLOAD_METADATA_PATH = DOWNLOADS_DIR / f"{REGION_CODE}.meta.json"


def _write_bytes_atomically(file_path: Path, content: bytes) -> None:
    file_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = file_path.with_suffix(file_path.suffix + ".tmp")
    try:
        temp_path.write_bytes(content)
        temp_path.replace(file_path)
    finally:
        temp_path.unlink(missing_ok=True)


def fetch(api_key: str | None = None, force: bool = False) -> bool:
    """Download Türkiye eBird hotspots CSV using the X-eBirdApiToken header."""
    if not force and DOWNLOADED_FILE_PATH.is_file() and DOWNLOAD_METADATA_PATH.is_file():
        return False

    load_dotenv()
    token = (api_key or os.getenv(API_KEY_ENV_VAR) or "").strip()
    if not token:
        raise ValueError(
            f"Missing eBird API key. Set {API_KEY_ENV_VAR} in environment/.env or pass api_key."
        )

    with requests.Session() as session:
        session.headers.update(
            {
                "User-Agent": USER_AGENT,
                "X-eBirdApiToken": token,
            }
        )
        response = session.get(API_URL, timeout=60)
        response.raise_for_status()

    retrieved_at = utc_now()
    dataset_updated_at = parse_http_datetime(response.headers.get("Last-Modified"))
    dataset_updated_at_source = (
        "http_last_modified" if dataset_updated_at is not None else None
    )

    _write_bytes_atomically(DOWNLOADED_FILE_PATH, response.content)
    write_metadata(
        DOWNLOAD_METADATA_PATH,
        DatasetMetadata(
            source_id=SOURCE_ID,
            source_url=API_URL,
            retrieved_at=retrieved_at,
            dataset_updated_at=dataset_updated_at,
            dataset_updated_at_source=dataset_updated_at_source,
        ),
    )
    return True


if __name__ == "__main__":
    print(f"Fetching eBird hotspots for '{REGION_CODE}' to '{DOWNLOADED_FILE_PATH}'...")
    was_downloaded = fetch()
    status = "downloaded" if was_downloaded else "skipped (existing)"
    print(f"Done! Status: {status}.")
