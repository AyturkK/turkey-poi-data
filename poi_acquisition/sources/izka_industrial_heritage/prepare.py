from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pdfplumber
from pdfplumber.page import Page

from poi_acquisition.metadata import (
    read_metadata,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR
from .fetch import (
    DOWNLOAD_METADATA_PATH,
    PDF_PATH,
    PDF_URL,
)

PROCESSED_DATA_DIR = DATA_DIR / "generated" / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
SITES_OUTPUT_PATH = PROCESSED_DATA_DIR / "industrial_heritage_sites.jsonl"
CONCEPTS_OUTPUT_PATH = PROCESSED_DATA_DIR / "concepts_and_groups.jsonl"
PROCESSED_METADATA_PATH = PROCESSED_DATA_DIR / "industrial_heritage_sites.meta.json"

_YEAR_RE = re.compile(r"\((\d{4})\)")
_PDF_DATE_RE = re.compile(r"D:(\d{4})(\d{2})(\d{2})")

# Part I: Liman Arkası Bölgesi (PDF pages 9..34, 1-indexed)
# Each entry: (start_pdf_page, start_side, end_pdf_page, end_side, name_tr, name_en, construction_year)
_PART1_SITES: list[tuple[int, str, int, str, str, str, int | None]] = [
    (9, "L", 17, "L", "Alsancak Demiryolu Yerleşkesi", "Alsancak Railroad Compound", None),
    (17, "R", 18, "L", "Halkapınar Cer Atölyeleri", "Halkapınar Railway Maintenance and Repair Shops", 1865),
    (18, "R", 20, "L", "İzmir Havagazı Fabrikası", "İzmir Coal-Gas Plant", 1859),
    (20, "R", 21, "L", "Tekel Sigara Fabrikası", "Tekel Cigarette Factory", 1884),
    (21, "R", 21, "R", "Eski Un Fabrikası I", "Old Flour Mill I", 1895),
    (22, "L", 22, "L", "Kiremit Fabrikası", "Tile Factory", None),
    (22, "R", 23, "L", "Tariş Alkol Fabrikası", "Tariş Distillery", None),
    (23, "R", 25, "L", "Tuzakoğlu Un Fabrikası", "Tuzakoğlu Flour Mill", None),
    (25, "R", 27, "L", "Bomonti-Nektar Bira Fabrikası", "Bomonti-Nektar Breweries", 1912),
    (27, "R", 28, "L", "Tekel Tütün Depoları (İzmir Mimarlık Merkezi)", "Tekel Tobacco Warehouses (Izmir Architectural Center)", None),
    (28, "R", 29, "L", "Şark Sanayi", "Şark Sanayi", 1924),
    (29, "R", 29, "R", "Gomel Yağ Fabrikası (Bağ Yağları)", "Gomel Oil Mill (Bağ Yağları)", 1928),
    (30, "L", 31, "R", "Elektrik Fabrikası", "Power Plant", 1928),
    (32, "L", 33, "L", "Sümerbank Basma Sanayi", "Sümerbank Printed Fabric Factory", 1928),
    (33, "R", 34, "L", "Eski Un Fabrikası II", "Old Flour Mill II", 1954),
    (34, "R", 34, "R", "Toprak Mahsulleri Ofisi (TMO) Siloları", "Turkish Grain Board (TMO) Silos", None),
]

# Part II sector & sub-sector headings by (pdf_page, side)
_PART2_SECTORS: list[tuple[int, str, str, str | None]] = [
    (35, "R", "Gıda İmalatı", None),
    (36, "R", "Gıda İmalatı", "Zeytinyağı İmalatı"),
    (42, "R", "Gıda İmalatı", "Gıda İmalatındaki Diğer Yapılar"),
    (44, "R", "Tütün İmalatı", None),
    (50, "L", "Dokuma-Tekstil İmalatı", None),
    (51, "R", "Ulaşım Sektörü", None),
    (52, "L", "Ulaşım Sektörü", "İzmir-Aydın Demiryolu Hattı"),
    (58, "R", "Ulaşım Sektörü", "İzmir-Kasaba Demiryolu Hattı"),
    (61, "R", "Ulaşım Sektörü", "Diğer Ulaşım Yapıları"),
    (62, "R", "Ulaşım Sektörü", "Fenerler"),
    (63, "R", "Kamusal Hizmetler", None),
    (66, "R", "Diğer Sektörler", None),
    (67, "L", "Diğer Sektörler", "Fabrikalar"),
    (67, "R", "Diğer Sektörler", "Depo Yapıları"),
    (68, "L", "Diğer Sektörler", "Tabakhaneler"),
    (68, "R", "Diğer Sektörler", "Haller"),
    (69, "L", "Diğer Sektörler", "Değirmenler"),
]

_SECTOR_TAXONOMY: list[dict[str, Any]] = [
    {
        "sector": "Gıda İmalatı",
        "sector_en": "The Food Industry",
        "subsectors": ["Zeytinyağı İmalatı", "Gıda İmalatındaki Diğer Yapılar"],
    },
    {
        "sector": "Tütün İmalatı",
        "sector_en": "Tobacco Manufacturing",
        "subsectors": [],
    },
    {
        "sector": "Dokuma-Tekstil İmalatı",
        "sector_en": "The Textile Industry",
        "subsectors": [],
    },
    {
        "sector": "Ulaşım Sektörü",
        "sector_en": "The Transportation Sector",
        "subsectors": [
            "İzmir-Aydın Demiryolu Hattı",
            "İzmir-Kasaba Demiryolu Hattı",
            "Diğer Ulaşım Yapıları",
            "Fenerler",
        ],
    },
    {
        "sector": "Kamusal Hizmetler",
        "sector_en": "The Public Services Sector",
        "subsectors": [],
    },
    {
        "sector": "Diğer Sektörler",
        "sector_en": "Other Sectors",
        "subsectors": [
            "Fabrikalar",
            "Depo Yapıları",
            "Tabakhaneler",
            "Haller",
            "Değirmenler",
        ],
    },
]


def _clean_pdf_text(text: str) -> str:
    """De-hyphenate line breaks and normalize whitespace."""
    # Join Turkish/Latin words broken across lines with a hyphen.
    joined = re.sub(r"([A-Za-zÇĞİÖŞÜçğıöşü])-\s*\n\s*([A-Za-zÇĞİÖŞÜçğıöşü])", r"\1\2", text)
    joined = re.sub(r"[ \t]*\n[ \t]*", " ", joined)
    return re.sub(r"\s+", " ", joined).strip()


def _parse_pdf_mod_date(pdf_metadata: dict[str, Any] | None) -> str | None:
    if not pdf_metadata:
        return None
    raw = str(pdf_metadata.get("ModDate") or pdf_metadata.get("CreationDate") or "")
    match = _PDF_DATE_RE.search(raw)
    if not match:
        return None
    return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"


def _half_page_bounds(page: Page, side: str) -> tuple[float, float]:
    if side == "L":
        return 45.0, page.width / 2.0 - 10.0
    return page.width / 2.0 + 10.0, page.width - 45.0


def _extract_tr_column_text(page: Page, side: str, min_top: float = 90.0) -> str:
    """Extract only the Turkish (left) column of a bilingual half-page."""
    xa, xb = _half_page_bounds(page, side)
    region = page.crop((xa, min_top, xb, page.height - 30.0))
    body_words = [
        w
        for w in region.extract_words(extra_attrs=["size"])
        if 7.5 <= w["size"] <= 8.5
    ]
    if not body_words:
        return ""

    x_min = min(w["x0"] for w in body_words)
    x_max = max(w["x1"] for w in body_words)

    # Bilingual pages span ~380-650pt across two columns; split at midpoint.
    if (x_max - x_min) > 360.0:
        tr_right = (x_min + x_max) / 2.0
    else:
        tr_right = x_max + 2.0

    tr_crop = page.crop((max(xa, x_min - 2.0), min_top, tr_right, page.height - 30.0))
    raw_text = tr_crop.extract_text() or ""
    return _clean_pdf_text(raw_text)


def _iter_half_pages(
    start_page: int,
    start_side: str,
    end_page: int,
    end_side: str,
) -> list[tuple[int, str]]:
    order: list[tuple[int, str]] = []
    for pno in range(start_page, end_page + 1):
        for side in ("L", "R"):
            if pno == start_page and start_side == "R" and side == "L":
                continue
            if pno == end_page and end_side == "L" and side == "R":
                continue
            order.append((pno, side))
    return order


def _extract_part1_sites(pdf: pdfplumber.PDF) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for start_p, start_s, end_p, end_s, name_tr, name_en, year in _PART1_SITES:
        chunks: list[str] = []
        for pno, side in _iter_half_pages(start_p, start_s, end_p, end_s):
            txt = _extract_tr_column_text(pdf.pages[pno - 1], side)
            if txt:
                chunks.append(txt)

        records.append(
            {
                "name": name_tr,
                "name_en": name_en,
                "section": "Bölüm I: Liman Arkası Bölgesi",
                "sector": "Liman Arkası Endüstriyel Mirası",
                "subsector": None,
                "construction_year": year,
                "province": "İzmir",
                "description": "\n\n".join(chunks),
                "pdf_pages": (
                    f"{start_p}" if start_p == end_p else f"{start_p}-{end_p}"
                ),
                "source_url": PDF_URL,
            }
        )
    return records


def _is_bold_word(word: dict[str, Any]) -> bool:
    font = str(word.get("fontname") or "")
    return (
        7.5 <= float(word.get("size", 0.0)) <= 8.6
        and any(tag in font for tag in ("Bold", "SemiBold", "Medium"))
    )


def _clean_site_name(raw_name: str) -> str:
    # De-hyphenate wrapped bold names and strip trailing Turkish possessive/punctuation.
    cleaned = re.sub(
        r"([A-Za-zÇĞİÖŞÜçğıöşü])-\s+([A-Za-zÇĞİÖŞÜçğıöşü])",
        r"\1\2",
        raw_name,
    )
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,.;:’'\"")
    return cleaned


def _extract_part2_sites(pdf: pdfplumber.PDF) -> list[dict[str, Any]]:
    """Extract bolded industrial heritage site mentions from Part II Turkish columns."""
    sector_lookup = {(pno, side): (sec, sub) for pno, side, sec, sub in _PART2_SECTORS}
    current_sector = "Gıda İmalatı"
    current_subsector: str | None = None

    sites: list[dict[str, Any]] = []
    seen_names: set[str] = set()

    for pno in range(35, 71):
        page = pdf.pages[pno - 1]
        for side in ("L", "R"):
            if (pno, side) in sector_lookup:
                current_sector, current_subsector = sector_lookup[(pno, side)]

            xa, xb = _half_page_bounds(page, side)
            region = page.crop((xa, 50.0, xb, page.height - 30.0))
            body_words = [
                w
                for w in region.extract_words(extra_attrs=["size", "fontname"])
                if 7.5 <= w["size"] <= 8.6
            ]
            if not body_words:
                continue

            x_min = min(w["x0"] for w in body_words)
            x_max = max(w["x1"] for w in body_words)
            tr_right = (x_min + x_max) / 2.0 if (x_max - x_min) > 360.0 else x_max + 2.0

            tr_words = [w for w in body_words if w["x0"] < tr_right]
            # Sort in reading order: line bucket (4pt), then x0.
            tr_words.sort(key=lambda w: (round(w["top"] / 4.0), w["x0"]))

            # Group contiguous bold words into site name spans.
            bold_runs: list[tuple[float, list[str]]] = []
            run_words: list[str] = []
            run_top: float = 0.0
            for w in tr_words:
                if _is_bold_word(w):
                    if not run_words:
                        run_top = float(w["top"])
                    run_words.append(w["text"])
                else:
                    if run_words:
                        bold_runs.append((run_top, run_words))
                        run_words = []
            if run_words:
                bold_runs.append((run_top, run_words))

            if not bold_runs:
                continue

            tr_page_text = _extract_tr_column_text(page, side, min_top=50.0)

            for _top, words_list in bold_runs:
                candidate = _clean_site_name(" ".join(words_list))
                if len(candidate) < 4 or candidate.isdigit():
                    continue
                # Filter out short bold connectors or English-only duplicate bleed-throughs.
                lowered = candidate.lower()
                if lowered in {"ve", "ile", "da", "de", "ise", "vb"}:
                    continue
                if any(
                    en_tok in lowered.split()
                    for en_tok in (
                        "compound",
                        "compounds",
                        "warehouse",
                        "watermill",
                        "windmill",
                        "windmills",
                        "mill",
                        "station",
                        "factory",
                        "lighthouse",
                        "railroad",
                        "railway",
                        "ferry",
                        "customs",
                    )
                ):
                    continue
                norm_key = lowered
                if norm_key in seen_names:
                    continue
                seen_names.add(norm_key)

                year_match = _YEAR_RE.search(candidate)
                sites.append(
                    {
                        "name": candidate,
                        "name_en": None,
                        "section": "Bölüm II: Merkez ve Çeper",
                        "sector": current_sector,
                        "subsector": current_subsector,
                        "construction_year": int(year_match.group(1))
                        if year_match
                        else None,
                        "province": "İzmir",
                        "description": tr_page_text,
                        "pdf_pages": str(pno),
                        "source_url": PDF_URL,
                    }
                )

    return sites


def _extract_concepts(pdf: pdfplumber.PDF) -> list[dict[str, Any]]:
    """Extract conceptual Introduction, Conclusion, and İZKA/DEÜ sector taxonomy."""
    intro_chunks = [
        txt
        for pno, side in [(5, "L"), (5, "R"), (6, "L"), (6, "R")]
        if (txt := _extract_tr_column_text(pdf.pages[pno - 1], side))
    ]
    conclusion_chunks = [
        txt
        for pno, side in [(71, "R"), (72, "L"), (72, "R")]
        if (txt := _extract_tr_column_text(pdf.pages[pno - 1], side))
    ]

    concepts: list[dict[str, Any]] = [
        {
            "record_type": "conceptual_overview",
            "name": "İzmir Endüstriyel Miras Envanteri — Giriş",
            "description": "\n\n".join(intro_chunks),
            "pdf_pages": "5-6",
            "source_url": PDF_URL,
        },
        {
            "record_type": "conceptual_overview",
            "name": "İzmir Endüstriyel Miras Envanteri — Sonuç",
            "description": "\n\n".join(conclusion_chunks),
            "pdf_pages": "71-72",
            "source_url": PDF_URL,
        },
        {
            "record_type": "taxonomy_classification",
            "name": "İZKA / DEÜ Endüstriyel Miras Sektörel Sınıflandırması",
            "sectors": _SECTOR_TAXONOMY,
            "description": (
                "İzmir Endüstriyel Miras Envanteri'nde kullanılan bölgesel (Liman Arkası / "
                "Merkez ve Çeper) ve sektörel (Gıda, Tütün, Dokuma-Tekstil, Ulaşım, "
                "Kamusal Hizmetler, Diğer Sektörler) sınıflandırma yapısı."
            ),
            "pdf_pages": "7-70",
            "source_url": PDF_URL,
        },
    ]
    return concepts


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


def prepare() -> tuple[int, int, str | None]:
    """Parse downloaded İZKA Industrial Heritage PDF offline."""
    if not PDF_PATH.is_file() or not DOWNLOAD_METADATA_PATH.is_file():
        raise FileNotFoundError(
            "Missing downloaded İZKA PDF or metadata. Please run fetch.py first."
        )

    download_metadata = read_metadata(DOWNLOAD_METADATA_PATH)

    with pdfplumber.open(PDF_PATH) as pdf:
        pdf_mod_date = _parse_pdf_mod_date(pdf.metadata)
        part1_sites = _extract_part1_sites(pdf)
        part2_sites = _extract_part2_sites(pdf)
        concepts = _extract_concepts(pdf)

    all_sites = part1_sites + part2_sites
    _write_jsonl(SITES_OUTPUT_PATH, all_sites)
    _write_jsonl(CONCEPTS_OUTPUT_PATH, concepts)

    processed_metadata = download_metadata.model_copy(
        update={
            "prepared_at": utc_now(),
            "dataset_updated_at": pdf_mod_date,
            "dataset_updated_at_source": (
                "pdf_metadata_mod_date" if pdf_mod_date else None
            ),
            "records": {},
        }
    )
    write_metadata(PROCESSED_METADATA_PATH, processed_metadata)

    return len(all_sites), len(concepts), pdf_mod_date


if __name__ == "__main__":
    print(f"Preparing İZKA Industrial Heritage dataset from '{PDF_PATH}'...")
    sites_count, concepts_count, mod_date = prepare()
    print(
        f"Saved {sites_count} industrial heritage sites to '{SITES_OUTPUT_PATH}' (PDF ModDate: {mod_date})."
    )
    print(f"Saved {concepts_count} concept records to '{CONCEPTS_OUTPUT_PATH}'.")
    print(f"Saved dataset metadata to '{PROCESSED_METADATA_PATH}'.")
