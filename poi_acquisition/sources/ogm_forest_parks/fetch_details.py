import csv
import time
from pathlib import Path

import pathvalidate
import requests

from ._paths import DATA_DIR
from .prepare_index import INDEX_FILE_PATH

DETAILS_DIR = DATA_DIR / "generated" / "downloads" / "details"
DETAILS_DIR.mkdir(parents=True, exist_ok=True)


def detail_file_path(slug: str) -> Path:
    return DETAILS_DIR / f"{slug}.html"


def _fetch_page(session: requests.Session, url: str, file_path: Path) -> None:
    response = session.get(url, timeout=30)
    response.raise_for_status()

    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_bytes(response.content)


def fetch_details(force: bool = False, delay_seconds: float = 0.1) -> tuple[int, int, list[str]]:
    """Download detail HTML pages for all parks in the index.

    Returns (downloaded_count, skipped_count, errors).
    """
    if not INDEX_FILE_PATH.is_file():
        raise FileNotFoundError(
            f"{INDEX_FILE_PATH} does not exist. Please run prepare_index.py first."
        )

    downloaded = 0
    skipped = 0
    errors: list[str] = []

    with (
        open(INDEX_FILE_PATH, "r", encoding="utf-8-sig", newline="") as f,
        requests.Session() as session,
    ):
        reader = csv.DictReader(f)
        for row in reader:
            url = (row.get("detail_url") or "").strip()
            slug = (row.get("slug") or "").strip()

            if not url or not slug:
                errors.append(f"Missing detail_url or slug for row: {row}")
                continue

            file_name = f"{slug}.html"
            if not pathvalidate.is_valid_filename(file_name, platform="auto"):
                errors.append(f"Invalid filename '{file_name}' for URL: {url}")
                continue

            file_path = detail_file_path(slug)
            if not pathvalidate.is_valid_filepath(str(file_path), platform="auto"):
                errors.append(f"Invalid file path '{file_path}' for URL: {url}")
                continue

            if not force and file_path.is_file():
                skipped += 1
                continue

            try:
                _fetch_page(session, url, file_path)
                downloaded += 1
                if delay_seconds > 0:
                    time.sleep(delay_seconds)
            except requests.RequestException as e:
                errors.append(f"Error fetching details for URL {url}: {e}")

    return downloaded, skipped, errors


if __name__ == "__main__":
    print(
        f"Fetching OGM Forest Parks detail pages from '{INDEX_FILE_PATH}' to '{DETAILS_DIR}'..."
    )
    downloaded, skipped, errors = fetch_details()
    for error in errors:
        print(error)
    print(
        f"Done! Downloaded: {downloaded}, Skipped (existing): {skipped}, Errors: {len(errors)}."
    )
