import json
import re
from urllib.parse import parse_qs, urljoin, urlparse

import pandas as pd
from bs4 import BeautifulSoup

from ._paths import DATA_DIR
from .fetch import BASE_URL, HOMEPAGE_HTML_PATH, MARINAS_LIST_HTML_PATH

PROCESSED_DATA_DIR = DATA_DIR / "generated" / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)

BEACHES_INDEX_PATH = PROCESSED_DATA_DIR / "beaches_index.csv"
MARINAS_INDEX_PATH = PROCESSED_DATA_DIR / "marinas_index.csv"

_MARKERS_PATTERN = re.compile(r"var\s+markers\s*=\s*eval\('(\[.*?\])'\);", re.DOTALL)


def _clean_text(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


def _extract_query_int(url: str, param_name: str) -> int | None:
    values = parse_qs(urlparse(url).query).get(param_name, [])
    if values and values[0].isdigit():
        return int(values[0])
    return None


def parse_beaches_index_html(html: str) -> list[dict]:
    match = _MARKERS_PATTERN.search(html)
    if match is None:
        raise ValueError("Could not find 'var markers = eval(...)' in homepage HTML.")

    markers = json.loads(match.group(1))
    records: list[dict] = []
    seen_ids: set[int] = set()

    for marker in markers:
        title_html = marker.get("Title") or ""
        title_soup = BeautifulSoup(title_html, "lxml")
        link = title_soup.find("a", href=True)
        if link is None:
            continue

        detail_url = urljoin(BASE_URL, link["href"].strip())
        beach_id = _extract_query_int(detail_url, "plaj_refno")
        if beach_id is None or beach_id in seen_ids:
            continue

        seen_ids.add(beach_id)
        records.append(
            {
                "beach_id": beach_id,
                "beach_name": _clean_text(link.get_text(" ", strip=True)),
                "latitude": marker.get("Lat"),
                "longitude": marker.get("Lng"),
                "detail_url": detail_url,
            }
        )

    if not records:
        raise ValueError("No beach records were parsed from homepage markers.")

    return records


def parse_marinas_index_html(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    records: list[dict] = []
    seen_ids: set[int] = set()

    for link in soup.find_all("a", href=True):
        href = link["href"].strip()
        if "marina.aspx" not in href.lower():
            continue

        name = _clean_text(link.get_text(" ", strip=True))
        if not name:
            continue

        detail_url = urljoin(BASE_URL, href)
        marina_id = _extract_query_int(detail_url, "marina_refno")
        if marina_id is None or marina_id in seen_ids:
            continue

        seen_ids.add(marina_id)
        records.append(
            {
                "marina_id": marina_id,
                "marina_name": name,
                "detail_url": detail_url,
            }
        )

    if not records:
        raise ValueError("No marina records were parsed from marinas list page.")

    return records


def prepare_index() -> tuple[pd.DataFrame, pd.DataFrame]:
    if not HOMEPAGE_HTML_PATH.is_file():
        raise FileNotFoundError(
            f"{HOMEPAGE_HTML_PATH} does not exist. Please run fetch.py first."
        )
    if not MARINAS_LIST_HTML_PATH.is_file():
        raise FileNotFoundError(
            f"{MARINAS_LIST_HTML_PATH} does not exist. Please run fetch.py first."
        )

    beaches_df = pd.DataFrame(
        parse_beaches_index_html(HOMEPAGE_HTML_PATH.read_text(encoding="utf-8"))
    )
    beaches_df.to_csv(BEACHES_INDEX_PATH, index=False, encoding="utf-8-sig")

    marinas_df = pd.DataFrame(
        parse_marinas_index_html(MARINAS_LIST_HTML_PATH.read_text(encoding="utf-8"))
    )
    marinas_df.to_csv(MARINAS_INDEX_PATH, index=False, encoding="utf-8-sig")

    return beaches_df, marinas_df


if __name__ == "__main__":
    print("Preparing TÜRÇEV Blue Flag beach and marina indexes...")
    beaches_df, marinas_df = prepare_index()
    print(f"Saved {len(beaches_df)} beaches to '{BEACHES_INDEX_PATH}'.")
    print(f"Saved {len(marinas_df)} marinas to '{MARINAS_INDEX_PATH}'.")
