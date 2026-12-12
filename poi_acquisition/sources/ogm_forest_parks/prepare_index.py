import re
from pathlib import Path, PurePosixPath
from urllib.parse import urljoin, urlparse

import pandas as pd
from bs4 import BeautifulSoup

from ._paths import DATA_DIR
from .fetch import BASE_URL, PAGES_DIR

PROCESSED_DATA_DIR = DATA_DIR / "generated" / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
INDEX_FILE_PATH = PROCESSED_DATA_DIR / "forest_parks_index.csv"

_ID_SUFFIX_PATTERN = re.compile(r"-(\d+)$")


def _clean_text(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


def _parse_listing_page(html: str, page_number: int) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    records: list[dict] = []

    for card in soup.find_all("a", class_="place-item", href=True):
        detail_url = urljoin(BASE_URL, card["href"].strip())
        slug = PurePosixPath(urlparse(detail_url).path).name

        id_match = _ID_SUFFIX_PATTERN.search(slug)
        park_id = int(id_match.group(1)) if id_match else None

        title_tag = card.find("strong")
        raw_name = title_tag.get_text(" ", strip=True) if title_tag else card.get("title", "")
        park_name = _clean_text(raw_name)

        img_tag = card.find("img", src=True)
        thumbnail_url = urljoin(BASE_URL, img_tag["src"].strip()) if img_tag else None

        records.append(
            {
                "park_id": park_id,
                "slug": slug,
                "park_name": park_name,
                "detail_url": detail_url,
                "thumbnail_url": thumbnail_url,
                "listing_page": page_number,
            }
        )

    return records


def _extract_page_number(path: Path) -> int:
    match = re.search(r"(\d+)", path.stem)
    return int(match.group(1)) if match else 0


def prepare_index() -> pd.DataFrame:
    page_files = sorted(PAGES_DIR.glob("page_*.html"), key=_extract_page_number)
    if not page_files:
        raise FileNotFoundError(
            f"No listing pages found in '{PAGES_DIR}'. Please run fetch.py first."
        )

    records: list[dict] = []
    seen_slugs: set[str] = set()

    for page_file in page_files:
        page_number = _extract_page_number(page_file)
        html = page_file.read_text(encoding="utf-8")
        for record in _parse_listing_page(html, page_number):
            if record["slug"] in seen_slugs:
                continue
            seen_slugs.add(record["slug"])
            records.append(record)

    if not records:
        raise ValueError("No OGM Forest Park records were parsed from listing pages.")

    df = pd.DataFrame(records)
    df.to_csv(INDEX_FILE_PATH, index=False, encoding="utf-8-sig")
    return df


if __name__ == "__main__":
    print(f"Preparing OGM Forest Parks index from '{PAGES_DIR}' to '{INDEX_FILE_PATH}'...")
    df = prepare_index()
    print(f"Saved {len(df)} unique parks to '{INDEX_FILE_PATH}'.")
