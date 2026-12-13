from __future__ import annotations

from urllib.parse import parse_qs, urljoin, urlparse

import pandas as pd
from bs4 import BeautifulSoup

from ._paths import DATA_DIR
from .fetch import DATAGOLF_BASE_URL, DOWNLOADED_INDEX_PATH

PROCESSED_DATA_DIR = DATA_DIR / "generated" / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
COURSES_INDEX_PATH = PROCESSED_DATA_DIR / "courses_index.csv"


def _clean_text(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


def _extract_course_id(url: str) -> str | None:
    values = parse_qs(urlparse(url).query).get("ncourse", [])
    return values[0].strip() if values and values[0].strip() else None


def parse_courses_index_html(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")
    tables = soup.find_all("table")
    if len(tables) < 2:
        raise ValueError("Could not find the courses table in TGF DataGolf HTML.")

    table = tables[1]
    records: list[dict] = []
    seen_ids: set[str] = set()

    for tr in table.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) < 4:
            continue

        link = tr.find("a", href=True)
        if link is None or "course.asp" not in link["href"].lower():
            continue

        detail_url = urljoin(DATAGOLF_BASE_URL, link["href"].strip())
        course_id = _extract_course_id(detail_url)
        if not course_id or course_id in seen_ids:
            continue

        seen_ids.add(course_id)
        values = [_clean_text(td.get_text(" ", strip=True)) for td in tds[:4]]
        sub_course_count = int(values[3]) if values[3].isdigit() else None

        records.append(
            {
                "course_id": course_id,
                "region": values[0] or None,
                "short_name": values[1] or None,
                "full_name": values[2] or None,
                "sub_course_count": sub_course_count,
                "detail_url": detail_url,
            }
        )

    if not records:
        raise ValueError("No golf course records were parsed from TGF DataGolf HTML.")

    return records


def prepare_index() -> pd.DataFrame:
    if not DOWNLOADED_INDEX_PATH.is_file():
        raise FileNotFoundError(
            f"{DOWNLOADED_INDEX_PATH} does not exist. Please run fetch.py first."
        )

    html = DOWNLOADED_INDEX_PATH.read_bytes().decode("utf-8", errors="replace")
    df = pd.DataFrame(parse_courses_index_html(html))
    df.to_csv(COURSES_INDEX_PATH, index=False, encoding="utf-8-sig")
    return df


if __name__ == "__main__":
    print(f"Preparing TGF Golf Courses index to '{COURSES_INDEX_PATH}'...")
    df = prepare_index()
    print(f"Saved {len(df)} golf facilities to '{COURSES_INDEX_PATH}'.")
