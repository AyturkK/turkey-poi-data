import csv
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

from ._paths import DATA_DIR
from .prepare_index import BEACHES_INDEX_PATH, MARINAS_INDEX_PATH

DETAILS_DIR = DATA_DIR / "generated" / "downloads" / "details"
BEACH_DETAILS_DIR = DETAILS_DIR / "beaches"
MARINA_DETAILS_DIR = DETAILS_DIR / "marinas"
BEACH_DETAILS_DIR.mkdir(parents=True, exist_ok=True)
MARINA_DETAILS_DIR.mkdir(parents=True, exist_ok=True)

_thread_local = threading.local()


def beach_detail_path(beach_id: int | str) -> Path:
    return BEACH_DETAILS_DIR / f"plaj_{beach_id}.html"


def marina_detail_path(marina_id: int | str) -> Path:
    return MARINA_DETAILS_DIR / f"marina_{marina_id}.html"


def _get_session() -> requests.Session:
    session = getattr(_thread_local, "session", None)
    if session is None:
        session = requests.Session()
        _thread_local.session = session
    return session


def _download_one(url: str, file_path: Path, delay_seconds: float) -> str | None:
    try:
        session = _get_session()
        response = session.get(url, timeout=30)
        response.raise_for_status()
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_bytes(response.content)
        if delay_seconds > 0:
            time.sleep(delay_seconds)
        return None
    except requests.RequestException as e:
        return f"Error fetching '{url}': {e}"


def _fetch_entity_details(
    index_path: Path,
    id_column: str,
    path_builder,
    *,
    force: bool = False,
    max_workers: int = 3,
    delay_seconds: float = 0.05,
) -> tuple[int, int, list[str]]:
    if not index_path.is_file():
        raise FileNotFoundError(
            f"{index_path} does not exist. Please run prepare_index.py first."
        )

    tasks: list[tuple[str, Path]] = []
    skipped = 0
    errors: list[str] = []

    with open(index_path, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            entity_id = (row.get(id_column) or "").strip()
            url = (row.get("detail_url") or "").strip()
            if not entity_id or not url:
                errors.append(f"Missing {id_column} or detail_url for row: {row}")
                continue

            file_path = path_builder(entity_id)
            if not force and file_path.is_file():
                skipped += 1
                continue

            tasks.append((url, file_path))

    downloaded = 0
    if tasks:
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [
                executor.submit(_download_one, url, file_path, delay_seconds)
                for url, file_path in tasks
            ]
            for future in as_completed(futures):
                error = future.result()
                if error is not None:
                    errors.append(error)
                else:
                    downloaded += 1

    return downloaded, skipped, errors


def fetch_details(
    force: bool = False,
    max_workers: int = 3,
    delay_seconds: float = 0.05,
) -> dict[str, tuple[int, int, list[str]]]:
    return {
        "beaches": _fetch_entity_details(
            BEACHES_INDEX_PATH,
            "beach_id",
            beach_detail_path,
            force=force,
            max_workers=max_workers,
            delay_seconds=delay_seconds,
        ),
        "marinas": _fetch_entity_details(
            MARINAS_INDEX_PATH,
            "marina_id",
            marina_detail_path,
            force=force,
            max_workers=max_workers,
            delay_seconds=delay_seconds,
        ),
    }


if __name__ == "__main__":
    print(f"Fetching TÜRÇEV Blue Flag detail pages to '{DETAILS_DIR}'...")
    results = fetch_details()
    for entity, (downloaded, skipped, errors) in results.items():
        for error in errors:
            print(error)
        print(
            f"  {entity}: downloaded={downloaded}, skipped={skipped}, errors={len(errors)}"
        )
    print("Done!")
