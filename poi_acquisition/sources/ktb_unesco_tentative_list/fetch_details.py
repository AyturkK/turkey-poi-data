import csv
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

import pathvalidate
import requests

from ._paths import DATA_DIR
from .prepare import PROCESSED_FILE_PATH

DOWNLOADS_DIR = DATA_DIR / "generated" / "downloads" / "details"
DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)


def _fetch_page(url: str, file_path: str | Path) -> None:
    response = requests.get(url, timeout=30)
    response.raise_for_status()

    file_path = Path(file_path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_bytes(response.content)


def fetch_details() -> list[str]:
    if not PROCESSED_FILE_PATH.is_file():
        raise FileNotFoundError(
            f"{PROCESSED_FILE_PATH} does not exist. Please run prepare.py first."
        )

    errors: list[str] = []

    with open(PROCESSED_FILE_PATH, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            url = (row.get("detail_url") or "").strip()
            if not url:
                errors.append(f"Missing detail URL for row: {row}")
                continue

            try:
                parsed_url = urlparse(url)
                file_name = PurePosixPath(parsed_url.path).name
            except (ValueError, TypeError) as e:
                errors.append(f"Malformed URL '{url}': {e}")
                continue

            if not file_name.strip() or not pathvalidate.is_valid_filename(
                file_name, platform="auto"
            ):
                errors.append(f"Invalid filename '{file_name}' for URL: {url}")
                continue

            file_path = DOWNLOADS_DIR / file_name
            if not pathvalidate.is_valid_filepath(str(file_path), platform="auto"):
                errors.append(f"Invalid file path '{file_path}' for URL: {url}")
                continue

            try:
                _fetch_page(url, file_path)
            except requests.RequestException as e:
                errors.append(f"Error fetching details for URL {url}: {e}")

    return errors


if __name__ == "__main__":
    print(
        f"Fetching KTB UNESCO Tentative List detail pages from '{PROCESSED_FILE_PATH}' to '{DOWNLOADS_DIR}'..."
    )
    errors = fetch_details()

    for error in errors:
        print(error)

    print(f"Done! Completed with {len(errors)} error(s).")
