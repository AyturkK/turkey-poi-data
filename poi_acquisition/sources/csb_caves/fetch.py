import re
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from ._paths import DATA_DIR

BASE_URL = "https://magaralar.gov.tr"
LIST_URL = f"{BASE_URL}/magaralar"
ABOUT_URL = f"{BASE_URL}/proje-hakkinda"

USER_AGENT = "Mozilla/5.0 (compatible; TurkeyPOIDataCollector/1.0)"

PAGES_DIR = DATA_DIR / "generated" / "downloads" / "pages"
PAGES_DIR.mkdir(parents=True, exist_ok=True)

ABOUT_HTML_PATH = PAGES_DIR / "proje_hakkinda.html"

_PAGE_URL_PATTERN = re.compile(r"/magaralar/(\d+)/?$")


def download_html(
    session: requests.Session,
    url: str,
    file_path: Path,
    force: bool = False,
) -> bool:
    """Download an HTML page and save it atomically."""
    if not force and file_path.is_file():
        return False

    response = session.get(url, timeout=30)
    response.raise_for_status()

    content_type = response.headers.get("Content-Type", "")
    if "text/html" not in content_type.lower():
        raise ValueError(f"Expected HTML from {url}, got {content_type!r}")

    file_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = file_path.with_suffix(file_path.suffix + ".tmp")

    try:
        temp_path.write_bytes(response.content)
        temp_path.replace(file_path)
    finally:
        temp_path.unlink(missing_ok=True)

    return True


def _page_file_path(page: int) -> Path:
    return PAGES_DIR / f"page_{page:02d}.html"


def _extract_max_page(html: str) -> int:
    soup = BeautifulSoup(html, "lxml")
    max_page = 1
    for a in soup.find_all("a", href=True):
        match = _PAGE_URL_PATTERN.search(a["href"].strip())
        if match:
            max_page = max(max_page, int(match.group(1)))
    return max_page


def fetch(force: bool = False, delay_seconds: float = 0.15) -> tuple[int, bool]:
    """Download all paginated cave list pages and the project-about concept page."""
    with requests.Session() as session:
        session.headers.update({"User-Agent": USER_AGENT})

        about_downloaded = download_html(
            session, ABOUT_URL, ABOUT_HTML_PATH, force=force
        )

        page = 1
        max_page = 1
        while page <= max_page:
            page_path = _page_file_path(page)
            url = LIST_URL if page == 1 else f"{LIST_URL}/{page}"
            was_downloaded = download_html(session, url, page_path, force=force)
            if was_downloaded and delay_seconds > 0:
                time.sleep(delay_seconds)

            html = page_path.read_text(encoding="utf-8")
            max_page = max(max_page, _extract_max_page(html))
            page += 1

    return max_page, about_downloaded


if __name__ == "__main__":
    print(f"Fetching CSB Caves listing and concept pages to '{PAGES_DIR}'...")
    total_pages, about_downloaded = fetch()
    about_status = "downloaded" if about_downloaded else "skipped (existing)"
    print(f"  listing pages: {total_pages}")
    print(f"  proje_hakkinda: {about_status}")
    print("Done!")
