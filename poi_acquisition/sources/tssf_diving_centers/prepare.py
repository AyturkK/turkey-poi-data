from __future__ import annotations

import json
import re

from bs4 import BeautifulSoup

from poi_acquisition.metadata import (
    DatasetMetadata,
    read_metadata,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR
from .fetch import (
    CENTER_TYPE,
    DOWNLOAD_METADATA_PATH,
    FORM_HTML_PATH,
    LIST_HTML_PATH,
    SERVICE_URL,
    SOURCE_ID,
    center_detail_path,
)

PROCESSED_DATA_DIR = DATA_DIR / "generated" / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)

DIVING_CENTERS_OUTPUT_PATH = PROCESSED_DATA_DIR / "diving_centers.jsonl"
SENSITIVE_OUTPUT_PATH = PROCESSED_DATA_DIR / "diving_centers.sensitive.jsonl"
PROCESSED_METADATA_PATH = PROCESSED_DATA_DIR / "diving_centers.meta.json"
CONCEPTS_OUTPUT_PATH = PROCESSED_DATA_DIR / "concepts_and_groups.jsonl"

SENSITIVE_FIELD_NAMES = [
    "authorized_person",
    "mobile",
    "guides",
    "instructors",
    "other_instructors",
]

_ROLE_PAREN_PATTERN = re.compile(r"\(([^()]+)\)")
_SYSTEM_HEADER_PATTERN = re.compile(r"^([A-ZÇĞİÖŞÜ0-9/&-]+)\s+EĞİTMENLERİ\b")


def _clean_text(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


def _normalize_optional(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = _clean_text(value)
    if not cleaned or cleaned == "-":
        return None
    return cleaned


def _split_lines(raw_text: str | None) -> list[str]:
    if not raw_text:
        return []
    lines: list[str] = []
    for raw_line in raw_text.splitlines():
        cleaned = _clean_text(raw_line)
        if cleaned and cleaned != "-":
            lines.append(cleaned)
    return lines


def _extract_non_personal_training_tags(other_instructors_raw: str | None) -> list[str]:
    """Extract only organizational/specialty tags (e.g. PADI, SSI, TANITIM DALIŞI) without names."""
    if not other_instructors_raw:
        return []

    tags: list[str] = []
    seen: set[str] = set()

    def _add(label: str) -> None:
        cleaned = _clean_text(label)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            tags.append(cleaned)

    for raw_line in other_instructors_raw.splitlines():
        line = _clean_text(raw_line)
        if not line:
            continue

        sys_match = _SYSTEM_HEADER_PATTERN.match(line)
        if sys_match:
            _add(sys_match.group(1))
            continue

        # Lines like "AD SOYAD (TANITIM DALIŞI)" -> keep only "TANITIM DALIŞI".
        if "EĞİTMENLERİ" not in line:
            for paren_content in _ROLE_PAREN_PATTERN.findall(line):
                _add(paren_content)

    return tags


def _parse_detail_dl(html: str) -> tuple[dict[str, str], dict[str, str]]:
    """Return (clean_text_map, multiline_raw_map) from the detail `<dl>` block."""
    soup = BeautifulSoup(html, "lxml")
    container = soup.find("div", class_="resultContainer") or soup.body
    dl = container.find("dl") if container else None
    if dl is None:
        raise ValueError("Could not find '<dl>' in TSSF center detail HTML.")

    clean_map: dict[str, str] = {}
    raw_map: dict[str, str] = {}
    for dt in dl.find_all("dt"):
        dd = dt.find_next_sibling("dd")
        if dd is None:
            continue
        key = _clean_text(dt.get_text(" ", strip=True))
        clean_map[key] = _clean_text(dd.get_text(" ", strip=True))
        raw_map[key] = dd.get_text("\n", strip=True)

    return clean_map, raw_map


def parse_list_rows(html: str) -> list[dict[str, str | None]]:
    """Parse summary rows from the nationwide diving centers listing table."""
    soup = BeautifulSoup(html, "lxml")
    table = soup.find("table", id="egitimMerkeziListe")
    if table is None:
        raise ValueError("Could not find '<table id=\"egitimMerkeziListe\">' in listing HTML.")

    rows: list[dict[str, str | None]] = []
    tbody = table.find("tbody") or table
    for tr in tbody.find_all("tr"):
        th = tr.find("th")
        tds = tr.find_all("td")
        if th is None or len(tds) < 5:
            continue

        registry_id = _clean_text(tds[0].get_text(" ", strip=True))
        if not registry_id.isdigit():
            continue

        rows.append(
            {
                "registry_id": registry_id,
                "center_name": _normalize_optional(th.get_text(" ", strip=True)),
                "authorization_valid_until": _normalize_optional(
                    tds[1].get_text(" ", strip=True)
                ),
                "authorized_person": _normalize_optional(
                    tds[2].get_text(" ", strip=True)
                ),
                "phone": _normalize_optional(tds[3].get_text(" ", strip=True)),
                "email": _normalize_optional(tds[4].get_text(" ", strip=True)),
            }
        )

    return rows


def build_center_records(
    list_row: dict[str, str | None],
    detail_html: str | None,
) -> tuple[dict, dict]:
    """Build (public_poi_record, restricted_sensitive_record) for one diving center."""
    registry_id = int(list_row["registry_id"] or "0")

    if detail_html is not None:
        clean_map, raw_map = _parse_detail_dl(detail_html)
    else:
        clean_map, raw_map = {}, {}

    center_name = (
        _normalize_optional(clean_map.get("Eğitim Merkezi Adı"))
        or list_row["center_name"]
    )
    valid_until = (
        _normalize_optional(clean_map.get("Yetki Belgesi Geçerlilik Tarihi"))
        or list_row["authorization_valid_until"]
    )
    phone = _normalize_optional(clean_map.get("Telefon Numarası")) or list_row["phone"]
    fax = _normalize_optional(clean_map.get("Faks"))
    email = _normalize_optional(clean_map.get("E-Posta Adresi")) or list_row["email"]
    website = _normalize_optional(clean_map.get("Web Sitesi"))
    address = _normalize_optional(clean_map.get("Adres"))

    other_instructors_raw = raw_map.get("Diğer Eğitmenler")
    training_tags = _extract_non_personal_training_tags(other_instructors_raw)

    # Public POI record: strictly free of personal names and personal mobile numbers.
    poi_record = {
        "registry_id": registry_id,
        "center_name": center_name,
        "center_type": CENTER_TYPE,
        "authorization_valid_until": valid_until,
        "address": address,
        "phone": phone,
        "fax": fax,
        "email": email,
        "website": website,
        "training_tags": training_tags,
        "source_url": SERVICE_URL,
    }

    # Restricted matching-only sidecar record: personal identifiers quarantined here.
    authorized_person = (
        _normalize_optional(clean_map.get("Yetkili Adı Soyadı"))
        or list_row["authorized_person"]
    )
    mobile = _normalize_optional(clean_map.get("Mobil"))
    guides = _split_lines(raw_map.get("Rehberler"))
    instructors = _split_lines(raw_map.get("Eğitmenler"))
    other_instructors = _split_lines(other_instructors_raw)

    sensitive_record = {
        "registry_id": registry_id,
        "sensitivity": "internal_matching_only",
        "authorized_person": authorized_person,
        "mobile": mobile,
        "guides": guides,
        "instructors": instructors,
        "other_instructors": other_instructors,
    }

    return poi_record, sensitive_record


def parse_form_classifications(form_html: str) -> list[dict]:
    """Extract TSSF's official center types and underwater specialty taxonomy."""
    soup = BeautifulSoup(form_html, "lxml")

    def _extract_options(select_name: str) -> list[str]:
        sel = soup.find("select", {"name": select_name})
        if sel is None:
            return []
        values: list[str] = []
        for opt in sel.find_all("option"):
            val = _clean_text(opt.get("value") or "")
            if val:
                values.append(val)
        return values

    center_types = _extract_options("egitimMerkeziTipi")
    specialties = _extract_options("uzmanlik")

    records: list[dict] = []
    if center_types:
        records.append(
            {
                "record_type": "source_classification_scheme",
                "scheme_id": "tssf_training_center_types",
                "scheme_name": "TSSF Eğitim Merkezi Tipleri",
                "source_url": SERVICE_URL,
                "categories": center_types,
            }
        )
    if specialties:
        records.append(
            {
                "record_type": "source_classification_scheme",
                "scheme_id": "tssf_underwater_specialties",
                "scheme_name": "TSSF Yetkili Sualtı Uzmanlık Branşları",
                "source_url": SERVICE_URL,
                "categories": specialties,
            }
        )
    return records


def _load_download_metadata() -> DatasetMetadata:
    if DOWNLOAD_METADATA_PATH.is_file():
        return read_metadata(DOWNLOAD_METADATA_PATH)
    return DatasetMetadata(source_id=SOURCE_ID, source_url=SERVICE_URL)


def prepare() -> tuple[int, int, list[str]]:
    if not LIST_HTML_PATH.is_file():
        raise FileNotFoundError(
            f"{LIST_HTML_PATH} does not exist. Please run fetch.py first."
        )

    download_metadata = _load_download_metadata()
    list_rows = parse_list_rows(LIST_HTML_PATH.read_text(encoding="utf-8"))
    if not list_rows:
        raise ValueError("No diving center rows were parsed from listing HTML.")

    poi_records: list[dict] = []
    sensitive_records: list[dict] = []
    errors: list[str] = []

    for row in list_rows:
        registry_id = row["registry_id"] or ""
        detail_path = center_detail_path(registry_id)
        detail_html: str | None = None
        if detail_path.is_file():
            detail_html = detail_path.read_text(encoding="utf-8")
        else:
            errors.append(f"Missing detail HTML for registry_id={registry_id}: {detail_path}")

        try:
            poi_rec, sens_rec = build_center_records(row, detail_html)
            poi_records.append(poi_rec)
            sensitive_records.append(sens_rec)
        except ValueError as exc:
            errors.append(f"Error parsing detail for registry_id={registry_id}: {exc}")

    with open(DIVING_CENTERS_OUTPUT_PATH, "w", encoding="utf-8") as out:
        out.writelines(
            json.dumps(rec, ensure_ascii=False) + "\n" for rec in poi_records
        )

    with open(SENSITIVE_OUTPUT_PATH, "w", encoding="utf-8") as out:
        out.writelines(
            json.dumps(rec, ensure_ascii=False) + "\n" for rec in sensitive_records
        )

    processed_metadata = download_metadata.model_copy(
        update={
            "prepared_at": utc_now(),
            "sensitive_file": SENSITIVE_OUTPUT_PATH.name,
            "sensitive_fields": SENSITIVE_FIELD_NAMES,
            "records": {},
        }
    )
    write_metadata(PROCESSED_METADATA_PATH, processed_metadata)

    concepts_count = 0
    if FORM_HTML_PATH.is_file():
        concept_records = parse_form_classifications(
            FORM_HTML_PATH.read_text(encoding="utf-8")
        )
        if concept_records:
            with open(CONCEPTS_OUTPUT_PATH, "w", encoding="utf-8") as out:
                out.writelines(
                    json.dumps(rec, ensure_ascii=False) + "\n"
                    for rec in concept_records
                )
            concepts_count = len(concept_records)

    return len(poi_records), concepts_count, errors


if __name__ == "__main__":
    print(f"Preparing TSSF Diving Centers dataset to '{PROCESSED_DATA_DIR}'...")
    centers_count, concepts_count, errors = prepare()
    for error in errors:
        print(error)
    print(
        f"Saved {centers_count} PII-free POI records to '{DIVING_CENTERS_OUTPUT_PATH}' ({len(errors)} error(s))."
    )
    print(
        f"Saved {centers_count} restricted matching-only records to '{SENSITIVE_OUTPUT_PATH}'."
    )
    print(f"Saved dataset metadata to '{PROCESSED_METADATA_PATH}'.")
    print(f"Saved {concepts_count} classification scheme record(s) to '{CONCEPTS_OUTPUT_PATH}'.")
