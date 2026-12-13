from __future__ import annotations

import csv
import time
from pathlib import Path

import pathvalidate
import requests

from ._paths import DATA_DIR
from .fetch import DEFAULT_HEADERS, download_html
from .prepare_index import COURSES_INDEX_PATH

DETAILS_DIR = DATA_DIR / "generated" / "downloads" / "details"
DETAILS_DIR.mkdir(parents=True, exist_ok=True)


def course_detail_path(course_id: str) -> Path:
    return DETAILS_DIR / f"course_{course_id}.html"


def fetch_details(
    force: bool = False,
    delay_seconds: float = 0.1,
) -> tuple[int, int, list[str]]:
    """Download detail HTML pages for all golf facilities in the index."""
    if not COURSES_INDEX_PATH.is_file():
        raise FileNotFoundError(
            f"{COURSES_INDEX_PATH} does not exist. Please run prepare_index.py first."
        )

    downloaded = 0
    skipped = 0
    errors: list[str] = []

    with (
        open(COURSES_INDEX_PATH, "r", encoding="utf-8-sig", newline="") as f,
        requests.Session() as session,
    ):
        session.headers.update(DEFAULT_HEADERS)
        for row in csv.DictReader(f):
            course_id = (row.get("course_id") or "").strip()
            url = (row.get("detail_url") or "").strip()
            if not course_id or not url:
                errors.append(f"Missing course_id or detail_url for row: {row}")
                continue

            file_name = f"course_{course_id}.html"
            if not pathvalidate.is_valid_filename(file_name, platform="auto"):
                errors.append(f"Invalid filename '{file_name}' for URL: {url}")
                continue

            file_path = course_detail_path(course_id)
            if not pathvalidate.is_valid_filepath(str(file_path), platform="auto"):
                errors.append(f"Invalid file path '{file_path}' for URL: {url}")
                continue

            try:
                response = download_html(session, url, file_path, force=force)
                if response is not None:
                    downloaded += 1
                    if delay_seconds > 0:
                        time.sleep(delay_seconds)
                else:
                    skipped += 1
            except (requests.RequestException, ValueError) as e:
                errors.append(f"Error fetching '{url}': {e}")

    return downloaded, skipped, errors


if __name__ == "__main__":
    print(f"Fetching TGF Golf Courses detail pages to '{DETAILS_DIR}'...")
    downloaded, skipped, errors = fetch_details()
    for error in errors:
        print(error)
    print(
        f"Done! Downloaded: {downloaded}, Skipped (existing): {skipped}, Errors: {len(errors)}."
    )
