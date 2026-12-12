import re
import time
from urllib.parse import parse_qs, urlparse

import requests
from bs4 import BeautifulSoup

from ._paths import DATA_DIR

BASE_URL = "https://benimormanim.ogm.gov.tr"
LIST_URL = f"{BASE_URL}/orman-parklari"

PAGES_DIR = DATA_DIR / "generated" / "downloads" / "pages"
PAGES_DIR.mkdir(parents=True, exist_ok=True)

_PAGE_NUMBER_PATTERN = re.compile(r"^\d+$")


def _extract_last_page(html: str) -> int:
    soup = BeautifulSoup(html, "html.parser")
    max_page = 1

    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "/orman-parklari" not in href:
            continue

        query = parse_qs(urlparse(href).query)
        for value in query.get("page", []):
            if _PAGE_NUMBER_PATTERN.match(value):
                max_page = max(max_page, int(value))

    return max_page


def _page_file_path(page: int):
    return PAGES_DIR / f"page_{page:02d}.html"


def fetch(force: bool = False, delay_seconds: float = 0.2) -> int:
    """Download all paginated OGM forest park listing pages to disk."""
    with requests.Session() as session:
        first_page_path = _page_file_path(1)
        if force or not first_page_path.is_file():
            response = session.get(LIST_URL, timeout=30)
            response.raise_for_status()
            first_page_path.write_bytes(response.content)

        first_html = first_page_path.read_text(encoding="utf-8")
        last_page = _extract_last_page(first_html)

        for page in range(2, last_page + 1):
            page_path = _page_file_path(page)
            if not force and page_path.is_file():
                continue

            response = session.get(LIST_URL, params={"page": page}, timeout=30)
            response.raise_for_status()
            page_path.write_bytes(response.content)

            if delay_seconds > 0:
                time.sleep(delay_seconds)

    return last_page


if __name__ == "__main__":
    print(f"Fetching OGM Forest Parks listing pages from '{LIST_URL}' to '{PAGES_DIR}'...")
    total_pages = fetch()
    print(f"Done! Saved {total_pages} listing page(s) to '{PAGES_DIR}'.")
