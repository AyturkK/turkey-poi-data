import re
from pathlib import Path, PurePosixPath
from urllib.parse import urljoin, urlparse

import pandas as pd
from bs4 import BeautifulSoup

from ._paths import DATA_DIR
from .fetch import BASE_URL, PAGES_DIR

PROCESSED_DATA_DIR = DATA_DIR / "generated" / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
CAVES_INDEX_PATH = PROCESSED_DATA_DIR / "caves_index.csv"

_BG_IMAGE_PATTERN = re.compile(r"background-image\s*:\s*url\(['\"]?([^'\")]+)['\"]?\)")


def _clean_text(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


def _extract_page_number(path: Path) -> int:
    match = re.search(r"(\d+)", path.stem)
    return int(match.group(1)) if match else 0


def parse_listing_page(html: str, page_number: int) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    records: list[dict] = []

    for link in soup.find_all("a", href=True):
        href = link["href"].strip()
        if "/detail/" not in href:
            continue

        detail_url = urljoin(BASE_URL, href)
        parts = [p for p in PurePosixPath(urlparse(detail_url).path).parts if p != "/"]
        # Expected: ['detail', '<slug>', '<id>']
        if len(parts) < 3 or not parts[-1].isdigit():
            continue

        cave_id = int(parts[-1])
        slug = parts[-2]

        title_tag = link.find("h4")
        province_tag = link.find("p")
        cave_name = _clean_text(title_tag.get_text(" ", strip=True)) if title_tag else ""
        province_card = (
            _clean_text(province_tag.get_text(" ", strip=True)) if province_tag else None
        )

        thumbnail_url = None
        content_div = link.find("div", class_="magaralar-content")
        if content_div and content_div.get("style"):
            bg_match = _BG_IMAGE_PATTERN.search(content_div["style"])
            if bg_match:
                thumbnail_url = urljoin(BASE_URL, bg_match.group(1).strip())

        records.append(
            {
                "cave_id": cave_id,
                "slug": slug,
                "cave_name": cave_name,
                "province_card": province_card,
                "thumbnail_url": thumbnail_url,
                "detail_url": detail_url,
                "listing_page": page_number,
            }
        )

    return records


def prepare_index() -> pd.DataFrame:
    page_files = sorted(PAGES_DIR.glob("page_*.html"), key=_extract_page_number)
    if not page_files:
        raise FileNotFoundError(
            f"No listing pages found in '{PAGES_DIR}'. Please run fetch.py first."
        )

    records: list[dict] = []
    seen_ids: set[int] = set()

    for page_file in page_files:
        page_number = _extract_page_number(page_file)
        html = page_file.read_text(encoding="utf-8")
        for record in parse_listing_page(html, page_number):
            if record["cave_id"] in seen_ids:
                continue
            seen_ids.add(record["cave_id"])
            records.append(record)

    if not records:
        raise ValueError("No CSB cave records were parsed from listing pages.")

    df = pd.DataFrame(records)
    df.to_csv(CAVES_INDEX_PATH, index=False, encoding="utf-8-sig")
    return df


if __name__ == "__main__":
    print(f"Preparing CSB Caves index from '{PAGES_DIR}' to '{CAVES_INDEX_PATH}'...")
    df = prepare_index()
    print(f"Saved {len(df)} unique caves to '{CAVES_INDEX_PATH}'.")
