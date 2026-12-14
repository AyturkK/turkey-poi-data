from __future__ import annotations

from pathlib import Path

import requests

from poi_acquisition.metadata import (
    DatasetMetadata,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR

SOURCE_ID = "mta_geological_heritage_proceedings"
PDF_URL = "https://assets.zyrosite.com/mp8qW9vrpKTbGGe0/15kitap-A85E8Rvx3qfB22aO.pdf"
USER_AGENT = "Mozilla/5.0 (compatible; TurkeyPOIDataCollector/1.0)"

DOWNLOADS_DIR = DATA_DIR / "generated" / "downloads"
DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)

PDF_PATH = DOWNLOADS_DIR / "15_paleontoloji_stratigrafi_calistayi_2014.pdf"
DOWNLOAD_METADATA_PATH = DOWNLOADS_DIR / "mta_geological_heritage_proceedings.meta.json"


def _write_bytes_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    try:
        temp_path.write_bytes(data)
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


def fetch(force: bool = False) -> bool:
    """Download the 15th Paleontology-Stratigraphy Workshop Proceedings Book (2014) PDF."""
    was_downloaded = False
    if force or not PDF_PATH.is_file():
        response = requests.get(
            PDF_URL,
            headers={"User-Agent": USER_AGENT},
            timeout=120,
        )
        response.raise_for_status()
        content_type = response.headers.get("Content-Type", "")
        if "pdf" not in content_type.lower() and not response.content.startswith(b"%PDF"):
            raise ValueError(f"Expected PDF from {PDF_URL}, got {content_type!r}")
        _write_bytes_atomic(PDF_PATH, response.content)
        was_downloaded = True

    if force or not DOWNLOAD_METADATA_PATH.is_file():
        write_metadata(
            DOWNLOAD_METADATA_PATH,
            DatasetMetadata(
                source_id=SOURCE_ID,
                source_url=PDF_URL,
                retrieved_at=utc_now(),
            ),
        )

    return was_downloaded


if __name__ == "__main__":
    print(f"Fetching proceedings PDF to '{PDF_PATH}'...")
    downloaded = fetch()
    status = "downloaded" if downloaded else "skipped (existing)"
    print(f"Done! ({status})")
