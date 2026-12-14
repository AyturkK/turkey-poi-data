from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pdfplumber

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
CANDIDATES_OUTPUT_PATH = PROCESSED_DATA_DIR / "geosite_candidates.jsonl"
CONCEPTS_OUTPUT_PATH = PROCESSED_DATA_DIR / "concepts_and_groups.jsonl"
PROCESSED_METADATA_PATH = PROCESSED_DATA_DIR / "geosite_candidates.meta.json"

_PDF_DATE_RE = re.compile(r"D:(\d{4})(\d{2})(\d{2})")
_RUNNING_HEADER_RE = re.compile(r"^15\.\s*Paleontoloji-Stratigrafi\s+Çalıştayı\s*", re.IGNORECASE)

# Relevant geological heritage & fossil value papers in the 2014 proceedings book.
# (tr_pages, en_pages, title, region, granularity, authors)
_CANDIDATE_PAPERS: list[tuple[list[int], list[int], str, str, str, list[str]]] = [
    (
        [33],
        [34],
        "Marmara Bölgesi Fosil Değerleri",
        "Marmara Bölgesi",
        "regional_synthesis",
        ["Huriye Demircan", "İzver Özkar Öngen", "Tanju Kaya"],
    ),
    (
        [35, 36],
        [37, 38],
        "Batı Karadeniz Fosil Değerleri",
        "Batı Karadeniz",
        "regional_synthesis",
        ["Çağrı Yılmaz"],
    ),
    (
        [39],
        [40],
        "Doğu Karadeniz Bölgesi Fosil Değerleri",
        "Doğu Karadeniz",
        "regional_synthesis",
        ["Raif Kandemir", "Emine Türk Öz", "İsmet Gedik"],
    ),
    (
        [41, 42],
        [43, 44],
        "Batı ve Güneybatı Anadolu Fosil Değerleri",
        "Batı ve Güneybatı Anadolu",
        "regional_synthesis",
        [
            "Mine Sezgül Kayseri Özer",
            "Bilal Sarı",
            "İsmail Işıntek",
            "Ezher Toker",
            "Funda Akgün",
            "Tanju Kaya",
        ],
    ),
    (
        [45],
        [46],
        "İç Anadolu Bölgesi Fosil Değerleri",
        "İç Anadolu Bölgesi",
        "regional_synthesis",
        ["Caner Kaya Özer"],
    ),
    (
        [47],
        [48],
        "Batı Torosların Fosil Değerleri",
        "Batı Toroslar",
        "regional_synthesis",
        ["Muhittin Görmüş", "Enis Kemal Sagular", "Kubilay Uysal"],
    ),
    (
        [49, 50],
        [51, 52],
        "Karaman Havzasının Jeositleri ve Jeoturizm Potansiyeli",
        "Karaman Havzası (Karaman / Konya)",
        "site_candidate",
        ["Yeşim Büyükmeriç"],
    ),
    (
        [55],
        [56],
        "Orta ve Doğu Akdeniz Bölgelerinin Fosil Park ve Jeosit Değerleri",
        "Orta ve Doğu Akdeniz (Mersin, Adana, Hatay, Osmaniye, Kahramanmaraş)",
        "regional_synthesis",
        ["Güldemin Darbaş"],
    ),
    (
        [59],
        [60],
        "Küçükkarakuyu (Yavuzeli-Gaziantep) Bölgesinin Doğal Sit Alanı Olarak Değerlendirilmesi",
        "Küçükkarakuyu (Yavuzeli, Gaziantep)",
        "site_candidate",
        ["Güldemin Darbaş", "Alican Kop"],
    ),
    (
        [105],
        [106],
        "Sivas Havzası Fosil İçeriği ve Jeosit Olarak Bir Öneri: İşhan-Bingöl Resifi",
        "İşhan-Bingöl Resifi (Sivas Havzası)",
        "site_candidate",
        ["Nazire Özgen Erdem"],
    ),
    (
        [107],
        [108],
        "Beşkonak Köyü (Kızılcahamam) Fosil Yatağı Yaprak Fosillerinden Birkaç Örnek",
        "Beşkonak Köyü (Kızılcahamam, Ankara)",
        "site_candidate",
        ["Korhan Çakır", "Cangül Acar", "Aynur Coşkun", "Funda Kavurmacı"],
    ),
]

_GEOLOGICAL_PERIODS: tuple[str, ...] = (
    "İnfrakambriyen",
    "Infrakambriyen",
    "Kambriyen",
    "Ordovisiyen",
    "Silüriyen",
    "Devoniyen",
    "Karbonifer",
    "Pensilvaniyen",
    "Permiyen",
    "Paleozoyik",
    "Triyas",
    "Jura",
    "Kretase",
    "Maestrihtiyen",
    "Mesozoyik",
    "Paleosen",
    "Eosen",
    "Oligosen",
    "Miyosen",
    "Serravaliyen",
    "Pliyosen",
    "Neojen",
    "Tersiyer",
    "Pleyistosen",
    "Kuvaterner",
)


def _parse_pdf_mod_date(pdf_metadata: dict[str, Any] | None) -> str | None:
    if not pdf_metadata:
        return None
    raw = str(pdf_metadata.get("ModDate") or pdf_metadata.get("CreationDate") or "")
    match = _PDF_DATE_RE.search(raw)
    if not match:
        return None
    return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"


def _clean_page_text(raw: str) -> str:
    lines: list[str] = []
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if _RUNNING_HEADER_RE.match(stripped):
            continue
        # Drop standalone page numbers at bottom of page.
        if stripped.isdigit() and len(stripped) <= 3:
            continue
        lines.append(stripped)

    joined = "\n".join(lines)
    # De-hyphenate words split across lines.
    joined = re.sub(
        r"([A-Za-zÇĞİÖŞÜçğıöşü])-\s*\n\s*([A-Za-zÇĞİÖŞÜçğıöşü])",
        r"\1\2",
        joined,
    )
    joined = re.sub(r"\s+", " ", joined).strip()
    return joined


def _extract_abstract_body(
    pdf: pdfplumber.PDF,
    page_numbers: list[int],
    marker: str,
    stop_markers: tuple[str, ...],
) -> str:
    full_text = " ".join(
        _clean_page_text(pdf.pages[pno - 1].extract_text() or "")
        for pno in page_numbers
    )
    # Start after ÖZ / ABSTRACT heading if present.
    marker_match = re.search(rf"\b{marker}\b", full_text)
    body = full_text[marker_match.end() :].strip() if marker_match else full_text

    # Trim trailing bibliography / references section.
    for stop in stop_markers:
        stop_match = re.search(rf"\b{stop}\b", body)
        if stop_match:
            body = body[: stop_match.start()].strip()

    return body


def _detect_geological_periods(text: str) -> list[str]:
    found: list[str] = []
    lowered = text.lower()
    for period in _GEOLOGICAL_PERIODS:
        if period.lower() in lowered:
            normalized = "İnfrakambriyen" if period == "Infrakambriyen" else period
            if normalized not in found:
                found.append(normalized)
    return found


def _format_page_range(pages: list[int]) -> str:
    return str(pages[0]) if len(pages) == 1 else f"{pages[0]}-{pages[-1]}"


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
    """Parse relevant geological heritage candidate abstracts from the 2014 proceedings PDF."""
    if not PDF_PATH.is_file() or not DOWNLOAD_METADATA_PATH.is_file():
        raise FileNotFoundError(
            "Missing downloaded proceedings PDF or metadata. Please run fetch.py first."
        )

    download_metadata = read_metadata(DOWNLOAD_METADATA_PATH)

    candidates: list[dict[str, Any]] = []
    concepts: list[dict[str, Any]] = []

    with pdfplumber.open(PDF_PATH) as pdf:
        pdf_mod_date = _parse_pdf_mod_date(pdf.metadata)

        # Conceptual overview: MTA Geological Heritage Research History & Inventory (p31 TR, p32 EN).
        mta_tr = _extract_abstract_body(
            pdf,
            [31],
            marker="ÖZ",
            stop_markers=("Değinilen Kaynaklar", "KAYNAKLAR", "Anahtar Kelimeler"),
        )
        mta_en = _extract_abstract_body(
            pdf,
            [32],
            marker="ABSTRACT",
            stop_markers=("References", "Keywords", "Key Words"),
        )
        concepts.append(
            {
                "record_type": "inventory_history_overview",
                "name": "MTA Genel Müdürlüğünde Jeolojik Miras Araştırmalarının Tarihçesi ve Jeolojik Miras Envanteri Veri Tabanı",
                "authors": [
                    "Erol Timur",
                    "Ceren Küçükuysal",
                    "Aynur Coşar",
                    "Sebahat Kaputoğlu",
                ],
                "publication_year": 2014,
                "description_tr": mta_tr,
                "description_en": mta_en,
                "pdf_pages": "31-32",
                "source_url": PDF_URL,
            }
        )

        for tr_pages, en_pages, title, region, granularity, authors in _CANDIDATE_PAPERS:
            abstract_tr = _extract_abstract_body(
                pdf,
                tr_pages,
                marker="ÖZ",
                stop_markers=("Değinilen Kaynaklar", "KAYNAKLAR", "Kaynaklar"),
            )
            abstract_en = _extract_abstract_body(
                pdf,
                en_pages,
                marker="ABSTRACT",
                stop_markers=("References", "REFERENCES"),
            )
            periods = _detect_geological_periods(abstract_tr)

            candidates.append(
                {
                    "name": title,
                    "location": region,
                    "candidate_granularity": granularity,
                    "is_verified_tourism_poi": False,
                    "candidate_status": "proceedings_abstract_candidate",
                    "geological_periods": periods,
                    "authors": authors,
                    "publication_year": 2014,
                    "latitude": None,
                    "longitude": None,
                    "description_tr": abstract_tr,
                    "description_en": abstract_en,
                    "pdf_pages": _format_page_range(tr_pages + en_pages),
                    "source_url": PDF_URL,
                }
            )

    _write_jsonl(CANDIDATES_OUTPUT_PATH, candidates)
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

    return len(candidates), len(concepts), pdf_mod_date


if __name__ == "__main__":
    print(f"Preparing geological heritage proceedings candidates from '{PDF_PATH}'...")
    candidates_count, concepts_count, mod_date = prepare()
    print(
        f"Saved {candidates_count} candidate records to '{CANDIDATES_OUTPUT_PATH}' (PDF ModDate: {mod_date})."
    )
    print(f"Saved {concepts_count} concept record(s) to '{CONCEPTS_OUTPUT_PATH}'.")
    print(f"Saved dataset metadata to '{PROCESSED_METADATA_PATH}'.")
