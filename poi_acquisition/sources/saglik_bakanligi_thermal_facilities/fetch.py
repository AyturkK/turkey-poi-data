from __future__ import annotations

import re
from datetime import date
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

import requests

from poi_acquisition.metadata import (
    DatasetMetadata,
    parse_http_datetime,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR

SOURCE_ID = "saglik_bakanligi_thermal_facilities"
PDF_URL = (
    "https://hsgm.saglik.gov.tr/depo/birimler/cevre-sagligi-db/"
    "Dokumanlar/Diger/KaplicaPeloditalossolistesi_21092019tesisDetay.pdf"
)
USER_AGENT = "Mozilla/5.0 (compatible; TurkeyPOIDataCollector/1.0)"

DOWNLOADS_DIR = DATA_DIR / "generated" / "downloads"
DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
DOWNLOADED_FILE_PATH = (
    DOWNLOADS_DIR / "KaplicaPeloditalossolistesi_21092019tesisDetay.pdf"
)
DOWNLOAD_METADATA_PATH = DOWNLOADS_DIR / "thermal_facilities.meta.json"

_FILENAME_DDMMYYYY_PATTERN = re.compile(r"(?<!\d)(\d{2})(\d{2})(\d{4})(?!\d)")


def extract_date_from_filename(url_or_name: str) -> str | None:
    """Extract an ISO-8601 date (YYYY-MM-DD) from a DDMMYYYY token in the filename."""
    file_name = PurePosixPath(urlparse(url_or_name).path).name or url_or_name
    match = _FILENAME_DDMMYYYY_PATTERN.search(file_name)
    if not match:
        return None
    day, month, year = int(match.group(1)), int(match.group(2)), int(match.group(3))
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def download_pdf(
    session: requests.Session,
    url: str,
    file_path: Path,
    metadata_path: Path,
    *,
    source_id: str,
    force: bool = False,
) -> bool:
    """Download a PDF file atomically and record its provenance metadata."""
    if not force and file_path.is_file() and metadata_path.is_file():
        return False

    response = session.get(url, timeout=60)
    response.raise_for_status()

    content_type = response.headers.get("Content-Type", "")
    if "pdf" not in content_type.lower() and not response.content.startswith(b"%PDF"):
        raise ValueError(f"Expected PDF from {url}, got {content_type!r}")

    retrieved_at = utc_now()

    # Prefer explicit date encoded in the official PDF filename over server Last-Modified.
    filename_date = extract_date_from_filename(url)
    if filename_date is not None:
        dataset_updated_at = filename_date
        dataset_updated_at_source = "filename_date"
    else:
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
    """Download the Ministry of Health thermal/peloid/thalassotherapy facilities PDF."""
    with requests.Session() as session:
        session.headers.update({"User-Agent": USER_AGENT})
        return download_pdf(
            session,
            PDF_URL,
            DOWNLOADED_FILE_PATH,
            DOWNLOAD_METADATA_PATH,
            source_id=SOURCE_ID,
            force=force,
        )


if __name__ == "__main__":
    print(f"Fetching Sağlık Bakanlığı thermal facilities PDF to '{DOWNLOADED_FILE_PATH}'...")
    was_downloaded = fetch()
    status = "downloaded" if was_downloaded else "skipped (existing)"
    print(f"Done! Status: {status}.")
