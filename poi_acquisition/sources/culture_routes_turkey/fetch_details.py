import csv
import time
from pathlib import Path

import pathvalidate
import requests

from ._paths import DATA_DIR
from .fetch import USER_AGENT, download_html
from .prepare_index import ROUTES_INDEX_PATH

DETAILS_DIR = DATA_DIR / "generated" / "downloads" / "details"
DETAILS_DIR.mkdir(parents=True, exist_ok=True)


def route_detail_path(slug: str) -> Path:
    return DETAILS_DIR / f"{slug}.html"


def fetch_details(
    force: bool = False,
    delay_seconds: float = 0.15,
) -> tuple[int, int, list[str]]:
    """Download HTML pages for all routes in the index."""
    if not ROUTES_INDEX_PATH.is_file():
        raise FileNotFoundError(
            f"{ROUTES_INDEX_PATH} does not exist. Please run prepare_index.py first."
        )

    downloaded = 0
    skipped = 0
    errors: list[str] = []

    with (
        open(ROUTES_INDEX_PATH, "r", encoding="utf-8-sig", newline="") as f,
        requests.Session() as session,
    ):
        session.headers.update({"User-Agent": USER_AGENT})
        for row in csv.DictReader(f):
            slug = (row.get("slug") or "").strip()
            url = (row.get("detail_url") or "").strip()
            if not slug or not url:
                errors.append(f"Missing slug or detail_url for row: {row}")
                continue

            file_name = f"{slug}.html"
            if not pathvalidate.is_valid_filename(file_name, platform="auto"):
                errors.append(f"Invalid filename '{file_name}' for URL: {url}")
                continue

            file_path = route_detail_path(slug)
            if not pathvalidate.is_valid_filepath(str(file_path), platform="auto"):
                errors.append(f"Invalid file path '{file_path}' for URL: {url}")
                continue

            try:
                was_downloaded = download_html(session, url, file_path, force=force)
                if was_downloaded:
                    downloaded += 1
                    if delay_seconds > 0:
                        time.sleep(delay_seconds)
                else:
                    skipped += 1
            except (requests.RequestException, ValueError) as e:
                errors.append(f"Error fetching '{url}': {e}")

    return downloaded, skipped, errors


if __name__ == "__main__":
    print(f"Fetching Culture Routes Turkey detail pages to '{DETAILS_DIR}'...")
    downloaded, skipped, errors = fetch_details()
    for error in errors:
        print(error)
    print(
        f"Done! Downloaded: {downloaded}, Skipped (existing): {skipped}, Errors: {len(errors)}."
    )
