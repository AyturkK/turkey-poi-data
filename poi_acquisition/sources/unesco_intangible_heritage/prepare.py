from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from poi_acquisition.metadata import (
    read_metadata,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR
from .fetch import (
    DOWNLOAD_METADATA_PATH,
    ICH_STATE_URL,
    STATE_PAGE_PATH,
    UNESCO_TR_PAGE_PATH,
    UNESCO_TR_URL,
    element_html_path,
)

PROCESSED_DATA_DIR = DATA_DIR / "generated" / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
CONCEPTS_OUTPUT_PATH = PROCESSED_DATA_DIR / "concepts_and_groups.jsonl"
PROCESSED_METADATA_PATH = PROCESSED_DATA_DIR / "concepts_and_groups.meta.json"

_ELEMENT_URL_RE = re.compile(r"/(RL|USL|BSP)/[^/]+-(\d{5})/?$")
_INSCRIBED_YEAR_RE = re.compile(r"\b(?:Inscribed|Selected)\s+in\s+(\d{4})\b", re.IGNORECASE)

_LIST_NAMES: dict[str, str] = {
    "RL": "Representative List of the Intangible Cultural Heritage of Humanity",
    "USL": "List of Intangible Cultural Heritage in Need of Urgent Safeguarding",
    "BSP": "Register of Good Safeguarding Practices",
}


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _extract_terms_after_heading(soup: BeautifulSoup, heading_text: str) -> list[str]:
    """Extract controlled-vocabulary term labels from the <ol class='terms'> after an <h3>."""
    for h3 in soup.find_all("h3"):
        if _clean_text(h3.get_text(" ", strip=True)).lower() != heading_text.lower():
            continue
        ol = h3.find_next("ol", class_="terms")
        if ol is None:
            return []
        terms: list[str] = []
        for link in ol.select("a.link.secondary"):
            label = _clean_text(link.get_text(" ", strip=True))
            if label and label not in terms:
                terms.append(label)
        return terms
    return []


def parse_state_page(state_html_path: Path) -> list[dict[str, Any]]:
    """Parse element summaries (id, name, ich_list, states, url) from the ICH state page."""
    soup = BeautifulSoup(
        state_html_path.read_text(encoding="utf-8", errors="replace"),
        "html.parser",
    )
    entries: list[dict[str, Any]] = []
    seen: set[str] = set()

    for row in soup.select("li.flex-table-row"):
        anchor = row.find("a", href=True)
        if not anchor:
            continue
        href = urljoin(ICH_STATE_URL, anchor["href"])
        match = _ELEMENT_URL_RE.search(href)
        if not match:
            continue

        ich_list = match.group(1)
        element_id = match.group(2)
        if element_id in seen:
            continue
        seen.add(element_id)

        meta_div = row.select_one("div.flex-table-cell-meta")
        raw_states = _clean_text(meta_div.get_text(" ", strip=True)) if meta_div else ""
        states = [s.strip() for s in raw_states.split(" - ") if s.strip()]

        entries.append(
            {
                "element_id": element_id,
                "name": _clean_text(anchor.get_text(" ", strip=True)),
                "ich_list": ich_list,
                "ich_list_name": _LIST_NAMES.get(ich_list, ich_list),
                "states": states,
                "source_url": href,
            }
        )

    if not entries:
        raise ValueError(f"No ICH element rows were parsed from '{state_html_path}'.")
    return entries


def parse_element_detail(detail_path: Path, summary: dict[str, Any]) -> dict[str, Any]:
    """Enrich a state-page element summary with fields from its UNESCO ICH detail page."""
    soup = BeautifulSoup(
        detail_path.read_text(encoding="utf-8", errors="replace"),
        "html.parser",
    )

    h1 = soup.find("h1")
    name = _clean_text(h1.get_text(" ", strip=True)) if h1 else summary["name"]

    element_item = soup.select_one("div.element-item")
    inscription_year: int | None = None
    inscription_note: str | None = None
    description_paragraphs: list[str] = []
    states: list[str] = list(summary["states"])

    if element_item is not None:
        country_p = element_item.select_one("p.element-country")
        if country_p is not None:
            parsed_states = [
                _clean_text(a.get_text(" ", strip=True))
                for a in country_p.find_all("a")
                if a.get_text(strip=True)
            ]
            if parsed_states:
                states = parsed_states

        for p in element_item.find_all("p", recursive=False):
            classes = p.get("class") or []
            if "element-country" in classes:
                continue
            txt = _clean_text(p.get_text(" ", strip=True))
            if not txt:
                continue
            year_match = _INSCRIBED_YEAR_RE.search(txt)
            if year_match and inscription_year is None:
                inscription_year = int(year_match.group(1))
                inscription_note = txt
                continue
            description_paragraphs.append(txt)

    domains = _extract_terms_after_heading(soup, "Domains of the Convention")
    concepts = _extract_terms_after_heading(soup, "Concepts")
    biomes = _extract_terms_after_heading(soup, "Biomes")

    return {
        "record_type": "intangible_heritage_element",
        "element_id": summary["element_id"],
        "name": name,
        "ich_list": summary["ich_list"],
        "ich_list_name": summary["ich_list_name"],
        "inscription_year": inscription_year,
        "inscription_note": inscription_note,
        "states": states,
        "is_multinational": len(states) > 1,
        "domains": domains,
        "concepts": concepts,
        "biomes": biomes,
        "description": "\n\n".join(description_paragraphs),
        "source_url": summary["source_url"],
    }


def parse_unesco_tr_overview(html_path: Path) -> dict[str, Any] | None:
    """Extract the Convention overview from the Turkish National Commission for UNESCO page."""
    if not html_path.is_file():
        return None

    soup = BeautifulSoup(
        html_path.read_text(encoding="utf-8", errors="replace"),
        "html.parser",
    )
    intro_paragraphs: list[str] = []
    for p in soup.find_all("p"):
        txt = _clean_text(p.get_text(" ", strip=True))
        if not txt or txt.startswith("©"):
            continue
        if "Convention for the Safeguarding of the Intangible Cultural Heritage" in txt:
            intro_paragraphs.append(txt)
            break

    if not intro_paragraphs:
        return None

    return {
        "record_type": "convention_overview",
        "element_id": None,
        "name": "Convention for the Safeguarding of the Intangible Cultural Heritage (Türkiye)",
        "ich_list": None,
        "ich_list_name": None,
        "inscription_year": None,
        "inscription_note": None,
        "states": ["Türkiye"],
        "is_multinational": False,
        "domains": [],
        "concepts": [],
        "biomes": [],
        "description": "\n\n".join(intro_paragraphs),
        "source_url": UNESCO_TR_URL,
    }


def _write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    try:
        with open(temp_path, "w", encoding="utf-8") as out:
            out.writelines(
                json.dumps(record, ensure_ascii=False) + "\n"
                for record in records
            )
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


def prepare() -> tuple[int, int | None]:
    """Parse downloaded UNESCO ICH pages into concepts_and_groups.jsonl."""
    if not STATE_PAGE_PATH.is_file() or not DOWNLOAD_METADATA_PATH.is_file():
        raise FileNotFoundError(
            "Missing downloaded UNESCO ICH files. Please run fetch.py first."
        )

    download_metadata = read_metadata(DOWNLOAD_METADATA_PATH)
    summaries = parse_state_page(STATE_PAGE_PATH)

    records: list[dict[str, Any]] = []
    overview = parse_unesco_tr_overview(UNESCO_TR_PAGE_PATH)
    if overview is not None:
        records.append(overview)

    years: list[int] = []
    for summary in summaries:
        detail_path = element_html_path(summary["element_id"])
        if not detail_path.is_file():
            raise FileNotFoundError(
                f"Missing element detail HTML '{detail_path}'. Please run fetch.py first."
            )
        record = parse_element_detail(detail_path, summary)
        if record["inscription_year"] is not None:
            years.append(record["inscription_year"])
        records.append(record)

    _write_jsonl(CONCEPTS_OUTPUT_PATH, records)

    max_year = max(years) if years else None
    processed_metadata = download_metadata.model_copy(
        update={
            "prepared_at": utc_now(),
            "dataset_updated_at": str(max_year) if max_year is not None else None,
            "dataset_updated_at_source": (
                "max_inscription_year" if max_year is not None else None
            ),
            "record_updated_at_field": "inscription_year",
            "record_updated_at_field_source": "unesco_ich_inscription_year",
            "records": {},
        }
    )
    write_metadata(PROCESSED_METADATA_PATH, processed_metadata)

    return len(records), max_year


if __name__ == "__main__":
    print(f"Preparing UNESCO Intangible Cultural Heritage to '{CONCEPTS_OUTPUT_PATH}'...")
    count, max_year = prepare()
    print(
        f"Saved {count} records to '{CONCEPTS_OUTPUT_PATH}' (max inscription year: {max_year})."
    )
    print(f"Saved dataset metadata to '{PROCESSED_METADATA_PATH}'.")
