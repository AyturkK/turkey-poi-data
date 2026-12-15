import re
from urllib.parse import urljoin

import pandas as pd
from bs4 import BeautifulSoup, Tag

from poi_acquisition.metadata import (
    DatasetMetadata,
    infer_retrieved_at,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR
from .fetch import DOWNLOADED_FILE_PATH, PAGE_URL

PROCESSED_DATA_DIR = DATA_DIR / "generated" / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
PROCESSED_FILE_PATH = PROCESSED_DATA_DIR / "unesco_world_heritage.csv"

_YEAR_PATTERN = re.compile(r"\[(\d{4})\]")
_TRAILING_LOCATION_PATTERN = re.compile(r"^(.*?)\s*\(([^()]+)\)\s*$")


def _clean_text(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


def _infer_heritage_type(ul_tag: Tag) -> str:
    """Infer UNESCO heritage type from the text immediately following the list."""
    for sibling in ul_tag.next_siblings:
        if isinstance(sibling, Tag):
            if sibling.name == "ul":
                break
            text = _clean_text(sibling.get_text(" ", strip=True)).lower()
        else:
            text = _clean_text(str(sibling)).lower()

        if not text:
            continue

        if "hem kültürel" in text and "doğal" in text:
            return "mixed"
        if "kültürel" in text:
            return "cultural"
        if "doğal" in text:
            return "natural"

    return "unknown"


def _split_name_and_location(raw_name: str) -> tuple[str, str | None]:
    match = _TRAILING_LOCATION_PATTERN.match(raw_name)
    if match:
        return match.group(1).strip(), match.group(2).strip()
    return raw_name, None


def _parse_world_heritage_html(html: str, base_url: str = PAGE_URL) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    article = soup.find("article", class_="art_loop")
    if article is None:
        raise ValueError("Could not find '<article class=\"art_loop\">' in HTML.")

    records: list[dict] = []

    for ul in article.find_all("ul"):
        heritage_type = _infer_heritage_type(ul)

        for li in ul.find_all("li", recursive=False):
            full_text = _clean_text(li.get_text(" ", strip=True))
            if not full_text:
                continue

            # Skip empty anchor artifacts left by the CMS editor.
            link = next(
                (a for a in li.find_all("a", href=True) if _clean_text(a.get_text())),
                None,
            )

            if link is not None:
                raw_name = _clean_text(link.get_text(" ", strip=True))
                detail_url = urljoin(base_url, link["href"].strip())
            else:
                raw_name = _YEAR_PATTERN.sub("", full_text).strip()
                detail_url = None

            year_match = _YEAR_PATTERN.search(full_text)
            inscription_year = int(year_match.group(1)) if year_match else None

            site_name, location = _split_name_and_location(raw_name)

            records.append(
                {
                    "site_name": site_name,
                    "location": location,
                    "inscription_year": inscription_year,
                    "heritage_type": heritage_type,
                    "detail_url": detail_url,
                }
            )

    if not records:
        raise ValueError("No UNESCO World Heritage records were parsed from HTML.")

    return records


def prepare() -> pd.DataFrame:
    if not DOWNLOADED_FILE_PATH.is_file():
        raise FileNotFoundError(
            f"{DOWNLOADED_FILE_PATH} does not exist. Please run fetch.py first."
        )

    html = DOWNLOADED_FILE_PATH.read_text(encoding="utf-8")
    records = _parse_world_heritage_html(html)
    df = pd.DataFrame(records)
    df.to_csv(PROCESSED_FILE_PATH, index=False, encoding="utf-8-sig")

    years = [r["inscription_year"] for r in records if r.get("inscription_year")]
    max_year = max(years) if years else None
    write_metadata(
        PROCESSED_FILE_PATH.with_name("unesco_world_heritage.meta.json"),
        DatasetMetadata(
            source_id="ktb_unesco_world_heritage",
            source_url="https://kvmgm.ktb.gov.tr/TR-44423/dunya-miras-listesi.html",
            retrieved_at=infer_retrieved_at([DOWNLOADED_FILE_PATH]),
            prepared_at=utc_now(),
            dataset_updated_at=str(max_year) if max_year is not None else None,
            dataset_updated_at_source=(
                "max_inscription_year" if max_year is not None else None
            ),
            record_updated_at_field="inscription_year",
            record_updated_at_field_source="unesco_inscription_year",
        ),
    )

    return df

if __name__ == "__main__":
    print(
        f"Preparing KTB UNESCO World Heritage data from '{DOWNLOADED_FILE_PATH}' to '{PROCESSED_FILE_PATH}'..."
    )
    df = prepare()
    print(f"Saved {len(df)} records to '{PROCESSED_FILE_PATH}'.")
