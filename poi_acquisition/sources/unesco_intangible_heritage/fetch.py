from __future__ import annotations

import re
import time
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from poi_acquisition.metadata import (
    DatasetMetadata,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR

SOURCE_ID = "unesco_intangible_heritage"
ICH_STATE_URL = "https://ich.unesco.org/en/state/turkiye-TR?info=elements-on-the-lists"
UNESCO_TR_URL = (
    "https://www.unesco.org.tr/Home/Page/1980"
    "?slug=List-of-the-Intangible-Cultural-Heritage-of-T%C3%BCrkiye"
)

USER_AGENT = "Mozilla/5.0 (compatible; TurkeyPOIDataCollector/1.0)"

DOWNLOADS_DIR = DATA_DIR / "generated" / "downloads"
ELEMENTS_DIR = DOWNLOADS_DIR / "elements"
ELEMENTS_DIR.mkdir(parents=True, exist_ok=True)

STATE_PAGE_PATH = DOWNLOADS_DIR / "state_turkiye.html"
UNESCO_TR_PAGE_PATH = DOWNLOADS_DIR / "unesco_tr_ich.html"
DOWNLOAD_METADATA_PATH = DOWNLOADS_DIR / "unesco_intangible_heritage.meta.json"

_ELEMENT_URL_RE = re.compile(r"/(RL|USL|BSP)/[^/]+-(\d{5})/?$")


def element_html_path(element_id: str) -> Path:
    return ELEMENTS_DIR / f"{element_id}.html"


def extract_element_links(state_html: str) -> list[tuple[str, str]]:
    """Return deduplicated (element_id, absolute_url) pairs from the UNESCO ICH state page."""
    soup = BeautifulSoup(state_html, "html.parser")
    results: list[tuple[str, str]] = []
    seen: set[str] = set()

    for row in soup.select("li.flex-table-row"):
        anchor = row.find("a", href=True)
        if not anchor:
            continue
        href = urljoin(ICH_STATE_URL, anchor["href"])
        match = _ELEMENT_URL_RE.search(href)
        if not match:
            continue
        element_id = match.group(2)
        if element_id in seen:
            continue
        seen.add(element_id)
        results.append((element_id, href))

    if not results:
        raise ValueError(
            "No UNESCO ICH element links were found on the Türkiye state page."
        )
    return results


def _download_html(
    session: requests.Session,
    url: str,
    file_path: Path,
    force: bool = False,
) -> bool:
    if not force and file_path.is_file():
        return False

    response = session.get(url, timeout=30)
    response.raise_for_status()

    file_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = file_path.with_suffix(file_path.suffix + ".tmp")
    try:
        temp_path.write_bytes(response.content)
        temp_path.replace(file_path)
    finally:
        temp_path.unlink(missing_ok=True)
    return True


def fetch(force: bool = False, delay_seconds: float = 0.15) -> tuple[int, int]:
    """Download UNESCO ICH Türkiye state page, UNESCO TR page, and all element detail pages."""
    downloaded_count = 0
    skipped_count = 0

    with requests.Session() as session:
        session.headers.update({"User-Agent": USER_AGENT})

        if _download_html(session, ICH_STATE_URL, STATE_PAGE_PATH, force=force):
            downloaded_count += 1
        else:
            skipped_count += 1

        if _download_html(session, UNESCO_TR_URL, UNESCO_TR_PAGE_PATH, force=force):
            downloaded_count += 1
        else:
            skipped_count += 1

        state_html = STATE_PAGE_PATH.read_text(encoding="utf-8", errors="replace")
        element_links = extract_element_links(state_html)

        for element_id, url in element_links:
            target = element_html_path(element_id)
            if _download_html(session, url, target, force=force):
                downloaded_count += 1
                if delay_seconds > 0:
                    time.sleep(delay_seconds)
            else:
                skipped_count += 1

    if force or not DOWNLOAD_METADATA_PATH.is_file():
        write_metadata(
            DOWNLOAD_METADATA_PATH,
            DatasetMetadata(
                source_id=SOURCE_ID,
                source_url=ICH_STATE_URL,
                retrieved_at=utc_now(),
            ),
        )

    return downloaded_count, skipped_count


if __name__ == "__main__":
    print(f"Fetching UNESCO Intangible Cultural Heritage pages to '{DOWNLOADS_DIR}'...")
    downloaded, skipped = fetch()
    print(f"Done! Downloaded: {downloaded}, skipped (existing): {skipped}.")
