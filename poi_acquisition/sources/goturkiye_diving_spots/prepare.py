from __future__ import annotations

import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup, Tag

from poi_acquisition.metadata import (
    DatasetMetadata,
    read_metadata,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR
from .fetch import (
    DOWNLOAD_METADATA_PATH,
    HUB_URL,
    PAGE_URLS,
    SOURCE_ID,
    page_html_path,
)

PROCESSED_DATA_DIR = DATA_DIR / "generated" / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
DIVING_SPOTS_PATH = PROCESSED_DATA_DIR / "diving_spots.jsonl"
CONCEPTS_PATH = PROCESSED_DATA_DIR / "concepts.jsonl"
PROCESSED_METADATA_PATH = PROCESSED_DATA_DIR / "diving_spots.meta.json"

_REQUIRED_PAGES: tuple[str, ...] = (
    "diving_hub",
    "mediterranean",
    "aegean",
    "canakkale",
)

# Metadata key-value labels used in Çanakkale wreck profiles.
_WRECK_FIELD_MAP: dict[str, str] = {
    "location": "location",
    "depth": "depth",
    "class": "vessel_type",
    "type": "vessel_type",
    "built": "built",
    "sunk": "sunk",
    "dimensions": "dimensions",
    "tonnage": "tonnage",
    "displacement": "tonnage",
    "weight": "tonnage",
    "commanded by": "commanded_by",
}

_FIELD_LINE_RE = re.compile(
    r"^(Location|Depth|Class|Type|Built|Sunk|Dimensions|Tonnage|Displacement|Weight|Commanded by)\s*:\s*(.+)$",
    re.IGNORECASE,
)

# Section banners or duplicate regional summaries inside canakkale.html.
_CANAKKALE_SKIP_BANNERS: set[str] = {
    "MASSÉNA AND SAGHALIEN",
}
_CANAKKALE_STOP_HEADINGS: set[str] = {
    "The Gulf of Saros (Çanakkale)",
    "Gallipoli Peninsula",
}


def _clean_text(text: str) -> str:
    """Decode HTML entities (including double-escaped ones) and collapse whitespace."""
    unescaped = html.unescape(text)
    return re.sub(r"\s+", " ", unescaped).strip()


def _clean_multiline_items(text: str) -> list[str]:
    """Split a multiline text block into cleaned, non-empty bullet strings."""
    unescaped = html.unescape(text)
    items: list[str] = []
    for line in unescaped.splitlines():
        cleaned = re.sub(r"\s+", " ", line).strip(" \t•-*")
        if cleaned:
            items.append(cleaned)
    return items


def _read_soup(html_path: Path) -> BeautifulSoup:
    return BeautifulSoup(
        html_path.read_text(encoding="utf-8", errors="replace"),
        "html.parser",
    )


def _richtext_blocks(soup: BeautifulSoup) -> list[Tag]:
    blocks = soup.select("div.payload-richtext")
    if not blocks:
        raise ValueError("No 'div.payload-richtext' blocks found in HTML.")
    return blocks


def parse_regional_page(
    html_path: Path,
    *,
    region: str,
    source_url: str,
    language: str = "tr",
) -> list[dict[str, Any]]:
    """Parse Mediterranean or Aegean page with <h5> destination headings."""
    soup = _read_soup(html_path)
    blocks = _richtext_blocks(soup)
    if len(blocks) < 2:
        raise ValueError(
            f"Expected at least 2 payload-richtext blocks in '{html_path}', found {len(blocks)}."
        )

    article_block = blocks[1]
    records: list[dict[str, Any]] = []
    current_name: str | None = None
    current_paragraphs: list[str] = []

    def _flush() -> None:
        if current_name is None:
            return
        records.append(
            {
                "name": current_name,
                "granularity": "diving_region",
                "region": region,
                "language": language,
                "location": None,
                "depth": None,
                "vessel_type": None,
                "built": None,
                "sunk": None,
                "dimensions": None,
                "tonnage": None,
                "commanded_by": None,
                "highlights": [],
                "description": "\n\n".join(current_paragraphs),
                "source_url": source_url,
            }
        )

    for child in article_block.children:
        if not isinstance(child, Tag):
            continue
        text = _clean_text(child.get_text(" ", strip=True))
        if not text:
            continue

        if child.name in ("h3", "h4", "h5"):
            _flush()
            current_name = text
            current_paragraphs = []
        elif child.name == "p" and current_name is not None:
            current_paragraphs.append(text)

    _flush()

    if not records:
        raise ValueError(f"No diving_region records were parsed from '{html_path}'.")
    return records


def _is_field_line(text: str) -> bool:
    return bool(_FIELD_LINE_RE.match(text))


def _is_all_caps_heading(text: str) -> bool:
    """Detect short all-caps titles such as 'BEBEK ROCKS' or 'TEKKE BAY (W BEACH) WRECKS'."""
    if len(text) > 60 or text.endswith((".", "!", "?", ":")):
        return False
    letters = [ch for ch in text if ch.isalpha()]
    return bool(letters) and all(ch.isupper() for ch in letters)


def parse_canakkale_page(
    html_path: Path,
    *,
    source_url: str,
) -> list[dict[str, Any]]:
    """Parse individual Gallipoli Historical Underwater Park dive sites from Çanakkale page."""
    soup = _read_soup(html_path)
    blocks = _richtext_blocks(soup)
    if len(blocks) < 2:
        raise ValueError(
            f"Expected at least 2 payload-richtext blocks in '{html_path}', found {len(blocks)}."
        )

    raw_paragraphs: list[str] = []
    for child in blocks[1].children:
        if not isinstance(child, Tag) or child.name != "p":
            continue
        raw_text = child.get_text()
        if not raw_text.strip():
            continue
        raw_paragraphs.append(raw_text)

    cleaned_paragraphs = [_clean_text(t) for t in raw_paragraphs]

    records: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    current_desc: list[str] = []
    expecting_highlights = False

    def _flush() -> None:
        if current is None:
            return
        # Deduplicate consecutive identical notes (e.g. Tekke Bay identification note).
        deduped_desc: list[str] = []
        for para in current_desc:
            if para not in deduped_desc:
                deduped_desc.append(para)
        current["description"] = "\n\n".join(deduped_desc)
        records.append(current)

    for idx, text in enumerate(cleaned_paragraphs):
        if text in _CANAKKALE_STOP_HEADINGS:
            break
        if text in _CANAKKALE_SKIP_BANNERS:
            continue

        if expecting_highlights and current is not None:
            current["highlights"].extend(_clean_multiline_items(raw_paragraphs[idx]))
            expecting_highlights = False
            continue

        if text.lower() == "what to see during the dive:":
            expecting_highlights = True
            continue

        next_text = cleaned_paragraphs[idx + 1] if idx + 1 < len(cleaned_paragraphs) else ""
        next_next_text = (
            cleaned_paragraphs[idx + 2] if idx + 2 < len(cleaned_paragraphs) else ""
        )

        is_title = (
            not _is_field_line(text)
            and len(text) <= 60
            and not text.endswith((".", "!", "?"))
            and (
                _is_field_line(next_text)
                or (_is_all_caps_heading(text) and _is_field_line(next_next_text))
                or _is_all_caps_heading(text)
            )
        )

        if is_title:
            _flush()
            current = {
                "name": text,
                "granularity": "dive_site",
                "region": "Çanakkale",
                "language": "en",
                "location": None,
                "depth": None,
                "vessel_type": None,
                "built": None,
                "sunk": None,
                "dimensions": None,
                "tonnage": None,
                "commanded_by": None,
                "highlights": [],
                "description": "",
                "source_url": source_url,
            }
            current_desc = []
            continue

        if current is None:
            continue

        field_match = _FIELD_LINE_RE.match(text)
        if field_match:
            raw_key = field_match.group(1).lower()
            value = field_match.group(2).strip()
            mapped_key = _WRECK_FIELD_MAP[raw_key]
            current[mapped_key] = value
        else:
            current_desc.append(text)

    _flush()

    if not records:
        raise ValueError(f"No dive_site records were parsed from '{html_path}'.")
    return records


def parse_diving_hub_concepts(
    html_path: Path,
    *,
    source_url: str,
) -> list[dict[str, Any]]:
    """Extract conceptual diving overview and regional taxonomy groups from the hub page."""
    soup = _read_soup(html_path)
    blocks = _richtext_blocks(soup)

    concepts: list[dict[str, Any]] = []

    # First block contains the page title (<h1>) and overall diving tourism intro (<p>).
    hero_block = blocks[0]
    h1 = hero_block.find("h1")
    intro_paragraphs = [
        _clean_text(p.get_text(" ", strip=True))
        for p in hero_block.find_all("p")
        if p.get_text(strip=True)
    ]
    concepts.append(
        {
            "record_type": "theme_overview",
            "name": _clean_text(h1.get_text(" ", strip=True)) if h1 else "Dalış GoTürkiye",
            "language": "tr",
            "description": "\n\n".join(intro_paragraphs),
            "source_url": source_url,
        }
    )

    # Regional group cards: Akdeniz, Ege, Çanakkale.
    region_meta = [
        ("Akdeniz", "tr", PAGE_URLS["mediterranean"]),
        ("Ege", "tr", PAGE_URLS["aegean"]),
        ("Çanakkale", "en", PAGE_URLS["canakkale"]),
    ]
    for idx, (region_name, lang, page_url) in enumerate(region_meta, start=1):
        if idx >= len(blocks):
            break
        paragraphs = [
            _clean_text(p.get_text(" ", strip=True))
            for p in blocks[idx].find_all("p")
            if p.get_text(strip=True)
        ]
        concepts.append(
            {
                "record_type": "region_group",
                "name": region_name,
                "language": lang,
                "description": "\n\n".join(paragraphs),
                "page_url": page_url,
                "source_url": source_url,
            }
        )

    return concepts


def parse_press_release_concept(
    html_path: Path,
    *,
    source_url: str,
) -> dict[str, Any] | None:
    """Optionally extract editorial diving routes overview from the press release page."""
    if not html_path.is_file():
        return None

    soup = _read_soup(html_path)
    blocks = soup.select("div.payload-richtext")
    if not blocks:
        return None

    h1 = soup.find("h1")
    paragraphs = [
        _clean_text(p.get_text(" ", strip=True))
        for block in blocks
        for p in block.find_all("p")
        if p.get_text(strip=True)
    ]
    if not paragraphs:
        return None

    return {
        "record_type": "editorial_overview",
        "name": _clean_text(h1.get_text(" ", strip=True))
        if h1
        else "Türkiye'nin En Güzel Dalış Rotaları",
        "language": "tr",
        "description": "\n\n".join(paragraphs),
        "source_url": source_url,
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


def _load_download_metadata() -> DatasetMetadata:
    if DOWNLOAD_METADATA_PATH.is_file():
        return read_metadata(DOWNLOAD_METADATA_PATH)

    # Preserve manual browser download time from the newest saved HTML file.
    latest_mtime = max(
        page_html_path(key).stat().st_mtime for key in _REQUIRED_PAGES
    )
    return DatasetMetadata(
        source_id=SOURCE_ID,
        source_url=HUB_URL,
        retrieved_at=datetime.fromtimestamp(latest_mtime, tz=timezone.utc),
    )


def prepare() -> tuple[int, int]:
    """Parse downloaded GoTürkiye diving HTML pages into diving_spots.jsonl and concepts.jsonl."""
    missing = [
        str(page_html_path(key))
        for key in _REQUIRED_PAGES
        if not page_html_path(key).is_file()
    ]
    if missing:
        raise FileNotFoundError(
            "Missing required HTML page(s). Run fetch.py or save pages manually: "
            + ", ".join(missing)
        )

    download_metadata = _load_download_metadata()

    diving_spots: list[dict[str, Any]] = []
    diving_spots.extend(
        parse_regional_page(
            page_html_path("mediterranean"),
            region="Akdeniz",
            source_url=PAGE_URLS["mediterranean"],
        )
    )
    diving_spots.extend(
        parse_regional_page(
            page_html_path("aegean"),
            region="Ege",
            source_url=PAGE_URLS["aegean"],
        )
    )
    diving_spots.extend(
        parse_canakkale_page(
            page_html_path("canakkale"),
            source_url=PAGE_URLS["canakkale"],
        )
    )

    concepts = parse_diving_hub_concepts(
        page_html_path("diving_hub"),
        source_url=PAGE_URLS["diving_hub"],
    )
    press_concept = parse_press_release_concept(
        page_html_path("press_release"),
        source_url=PAGE_URLS["press_release"],
    )
    if press_concept is not None:
        concepts.append(press_concept)

    _write_jsonl(DIVING_SPOTS_PATH, diving_spots)
    _write_jsonl(CONCEPTS_PATH, concepts)

    processed_metadata = download_metadata.model_copy(
        update={
            "prepared_at": utc_now(),
            "records": {},
        }
    )
    write_metadata(PROCESSED_METADATA_PATH, processed_metadata)

    return len(diving_spots), len(concepts)


if __name__ == "__main__":
    print(f"Preparing GoTürkiye diving spots to '{PROCESSED_DATA_DIR}'...")
    spots_count, concepts_count = prepare()
    print(f"Saved {spots_count} diving spots to '{DIVING_SPOTS_PATH}'.")
    print(f"Saved {concepts_count} concept records to '{CONCEPTS_PATH}'.")
    print(f"Saved dataset metadata to '{PROCESSED_METADATA_PATH}'.")
