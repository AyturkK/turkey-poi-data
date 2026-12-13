from __future__ import annotations

import json
import re
from pathlib import Path

from bs4 import BeautifulSoup

from poi_acquisition.metadata import (
    DatasetMetadata,
    read_metadata,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR
from .fetch import (
    BASE_URL,
    CI_CONCEPT_HTML_PATH,
    CI_CONCEPT_URL,
    DATABASE_PAGE_URL,
    DOWNLOAD_METADATA_PATH,
    GUA_CONCEPT_HTML_PATH,
    GUA_CONCEPT_URL,
    PAGES_DIR,
    SOURCE_ID,
)

PROCESSED_DATA_DIR = DATA_DIR / "generated" / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)

CONCEPTS_OUTPUT_PATH = PROCESSED_DATA_DIR / "concepts_and_groups.jsonl"
PROCESSED_METADATA_PATH = PROCESSED_DATA_DIR / "concepts_and_groups.meta.json"

GASTRONOMY_PRODUCT_GROUPS: set[str] = {
    "Alkolsüz içecekler",
    "Bal",
    "Biralar ve diğer alkollü içkiler",
    "Çikolata, şekerleme ve türevi ürünler",
    "Dondurmalar ve yenilebilir buzlar",
    "Fırıncılık ve pastacılık mamulleri, hamur işleri, tatlılar",
    "İşlenmiş ve işlenmemiş et ürünleri",
    "İşlenmiş ve işlenmemiş meyve ve sebzeler ile mantarlar",
    "Peynirler",
    "Peynirler ve tereyağı dışında kalan süt ürünleri",
    "Tereyağı dâhil katı ve sıvı yağlar",
    "Yemekler ve çorbalar",
    "Yiyecekler için çeşni / lezzet vericiler, soslar ve tuz",
}

TRADITIONAL_CRAFT_PRODUCT_GROUPS: set[str] = {
    "Dokumalar",
    "Halılar ve kilimler",
    "Halılar, kilimler ve dokumalar dışında kalan el sanatı ürünleri",
}

_ISO_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _clean_text(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


def classify_product_domain(product_group: str | None) -> str:
    """Classify a TÜRKPATENT product group into a high-level thematic domain."""
    if not product_group:
        return "agriculture_or_other"
    if product_group in GASTRONOMY_PRODUCT_GROUPS:
        return "gastronomy"
    if product_group in TRADITIONAL_CRAFT_PRODUCT_GROUPS:
        return "traditional_crafts"
    return "agriculture_or_other"


def _is_turkey_relevant(item: dict) -> bool:
    """Keep records belonging to Türkiye; exclude purely foreign treaty entries."""
    country = ((item.get("country") or {}).get("name") or "").strip()
    city = ((item.get("city") or {}).get("name") or "").strip()
    if country == "Türkiye":
        return True
    return bool(not country and city and city != "Yurtdışı")


def _extract_page_number(path: Path) -> int:
    match = re.search(r"(\d+)", path.stem)
    return int(match.group(1)) if match else 0


def _parse_concept_html(
    html_path: Path,
    concept_id: str,
    concept_name: str,
    source_url: str,
) -> dict:
    soup = BeautifulSoup(html_path.read_text(encoding="utf-8"), "lxml")
    main = soup.find("main") or soup.body
    if main is None:
        raise ValueError(f"Could not find main content in '{html_path}'.")

    for nav in main.find_all("nav"):
        nav.decompose()

    blocks: list[str] = []
    for el in main.find_all(["h1", "h2", "h3", "p", "li"]):
        if el.name == "p" and el.find_parent("li") is not None:
            continue
        text = _clean_text(el.get_text(" ", strip=True))
        if not text or text == "/":
            continue
        if not blocks or blocks[-1] != text:
            blocks.append(text)

    return {
        "record_type": "concept",
        "concept_id": concept_id,
        "concept_name": concept_name,
        "source_url": source_url,
        "text": "\n\n".join(blocks),
    }


def _build_gi_record(item: dict) -> dict:
    gi_id = int(item["id"])
    product_group = ((item.get("productGroup") or {}).get("name") or "").strip() or None
    indication_type = ((item.get("type") or {}).get("name") or "").strip() or None
    status = ((item.get("status") or {}).get("name") or "").strip() or None
    province = ((item.get("city") or {}).get("name") or "").strip() or None
    district_raw = item.get("district")
    if isinstance(district_raw, dict):
        district = (district_raw.get("name") or "").strip() or None
    elif isinstance(district_raw, str):
        district = district_raw.strip() or None
    else:
        district = None
    country = ((item.get("country") or {}).get("name") or "").strip() or None

    picture = (item.get("picture") or "").strip()
    image_url = f"{BASE_URL}/files/GeographicalSigns/{picture}" if picture else None

    return {
        "record_type": "geographical_indication",
        "gi_id": gi_id,
        "name": _clean_text(str(item.get("name") or "")),
        "domain": classify_product_domain(product_group),
        "product_group": product_group,
        "indication_type": indication_type,
        "status": status,
        "registered": bool(item.get("registered")),
        "province": province,
        "district": district,
        "country": country,
        "file_number": (item.get("fileNumber") or "").strip() or None,
        "application_date": (item.get("applicationDate") or "").strip() or None,
        "registration_number": (item.get("registrationNumber") or "").strip() or None,
        "registration_date": (item.get("registrationDate") or "").strip() or None,
        "registrant": _clean_text(str(item.get("applicantOrRegistrant") or "")) or None,
        "image_url": image_url,
        "source_url": DATABASE_PAGE_URL,
    }


def _load_download_metadata() -> DatasetMetadata:
    if DOWNLOAD_METADATA_PATH.is_file():
        return read_metadata(DOWNLOAD_METADATA_PATH)
    return DatasetMetadata(source_id=SOURCE_ID, source_url=DATABASE_PAGE_URL)


def prepare() -> tuple[int, int, str | None]:
    """Build concepts_and_groups.jsonl and sidecar metadata offline.

    Returns (gi_records_count, excluded_foreign_count, max_observed_date).
    """
    page_files = sorted(
        PAGES_DIR.glob("signs_page_*.json"),
        key=_extract_page_number,
    )
    if not page_files:
        raise FileNotFoundError(
            f"No signs_page_*.json files found in '{PAGES_DIR}'. Please run fetch.py first."
        )

    output_records: list[dict] = []

    if CI_CONCEPT_HTML_PATH.is_file():
        output_records.append(
            _parse_concept_html(
                CI_CONCEPT_HTML_PATH,
                concept_id="turkpatent_geographical_indication_definition",
                concept_name="Coğrafi İşaret, Menşe Adı ve Mahreç İşareti Tanımı (TÜRKPATENT)",
                source_url=CI_CONCEPT_URL,
            )
        )
    if GUA_CONCEPT_HTML_PATH.is_file():
        output_records.append(
            _parse_concept_html(
                GUA_CONCEPT_HTML_PATH,
                concept_id="turkpatent_traditional_product_name_definition",
                concept_name="Geleneksel Ürün Adı Tanımı (TÜRKPATENT)",
                source_url=GUA_CONCEPT_URL,
            )
        )

    gi_records: list[dict] = []
    seen_ids: set[int] = set()
    excluded_foreign = 0
    observed_types: set[str] = set()
    observed_groups: dict[str, str] = {}
    observed_dates: list[str] = []

    for page_file in page_files:
        payload = json.loads(page_file.read_text(encoding="utf-8"))
        for item in payload.get("items", []):
            item_id = item.get("id")
            if item_id is None or int(item_id) in seen_ids:
                continue
            seen_ids.add(int(item_id))

            if not _is_turkey_relevant(item):
                excluded_foreign += 1
                continue

            rec = _build_gi_record(item)
            gi_records.append(rec)

            if rec["indication_type"]:
                observed_types.add(rec["indication_type"])
            if rec["product_group"]:
                observed_groups[rec["product_group"]] = rec["domain"]

            for date_val in (rec["registration_date"], rec["application_date"]):
                if date_val and _ISO_DATE_PATTERN.match(date_val):
                    observed_dates.append(date_val)

    if not gi_records:
        raise ValueError("No Türkiye geographical indication records were parsed.")

    output_records.append(
        {
            "record_type": "source_classification_scheme",
            "scheme_id": "turkpatent_indication_types",
            "scheme_name": "TÜRKPATENT Coğrafi İşaret ve Geleneksel Ürün Tescil Türleri",
            "source_url": DATABASE_PAGE_URL,
            "categories": sorted(observed_types),
        }
    )
    output_records.append(
        {
            "record_type": "source_classification_scheme",
            "scheme_id": "turkpatent_product_groups",
            "scheme_name": "TÜRKPATENT Ürün Grupları",
            "source_url": DATABASE_PAGE_URL,
            "categories": [
                {"product_group": grp, "domain": dom}
                for grp, dom in sorted(observed_groups.items())
            ],
        }
    )
    output_records.extend(gi_records)

    with open(CONCEPTS_OUTPUT_PATH, "w", encoding="utf-8") as out:
        out.writelines(
            json.dumps(rec, ensure_ascii=False) + "\n" for rec in output_records
        )

    max_observed_date = max(observed_dates) if observed_dates else None
    download_metadata = _load_download_metadata()
    processed_metadata = download_metadata.model_copy(
        update={
            "prepared_at": utc_now(),
            "dataset_updated_at": max_observed_date,
            "dataset_updated_at_source": (
                "max_registration_or_application_date" if max_observed_date else None
            ),
            "records": {},
        }
    )
    write_metadata(PROCESSED_METADATA_PATH, processed_metadata)

    return len(gi_records), excluded_foreign, max_observed_date


if __name__ == "__main__":
    print(
        f"Preparing TÜRKPATENT Geographical Indications to '{CONCEPTS_OUTPUT_PATH}'..."
    )
    gi_count, excluded_foreign, max_date = prepare()
    print(
        f"Saved {gi_count} Türkiye GI records (+ concept/scheme records) to '{CONCEPTS_OUTPUT_PATH}' "
        f"(excluded {excluded_foreign} foreign record(s); max date: {max_date})."
    )
    print(f"Saved dataset metadata to '{PROCESSED_METADATA_PATH}'.")
