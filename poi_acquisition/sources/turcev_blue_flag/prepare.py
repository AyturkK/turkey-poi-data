import csv
import json
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from poi_acquisition.metadata import (
    DatasetMetadata,
    infer_retrieved_at,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR
from .fetch import BASE_URL
from .fetch_details import beach_detail_path, marina_detail_path
from .prepare_index import BEACHES_INDEX_PATH, MARINAS_INDEX_PATH

PROCESSED_DATA_DIR = DATA_DIR / "generated" / "processed"
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)

BEACHES_OUTPUT_PATH = PROCESSED_DATA_DIR / "beaches.jsonl"
MARINAS_OUTPUT_PATH = PROCESSED_DATA_DIR / "marinas.jsonl"

_MARKERS_PATTERN = re.compile(r"var\s+markers\s*=\s*eval\('(\[.*?\])'\);", re.DOTALL)
_YEAR_PATTERN = re.compile(r"\b(19\d{2}|20\d{2})\b")

_BEACH_SURFACE_FIELDS = [
    ("ContentPlaceHolder1_lblKum", "Kum"),
    ("ContentPlaceHolder1_lblCakil", "Çakıl"),
    ("ContentPlaceHolder1_lblKayalik", "Kayalık"),
    ("ContentPlaceHolder1_lblAhsapiskele", "Ahşap İskele"),
    ("ContentPlaceHolder1_lblBetonPlatform", "Beton Platform"),
]

_BEACH_ACTIVITY_FIELDS = [
    ("ContentPlaceHolder1_lblPlajSporlari", "Plaj Sporları"),
    ("ContentPlaceHolder1_lblSuSporlari", "Su Sporları"),
]

_BEACH_SENSITIVE_AREA_FIELDS = [
    ("ContentPlaceHolder1_lblDogalSit", "Doğal Sit"),
    ("ContentPlaceHolder1_lblOzelCevreKoruma", "Özel Çevre Koruma Alanı"),
    ("ContentPlaceHolder1_lblArkeolojikSit", "Arkeolojik Sit"),
    ("ContentPlaceHolder1_lblCaretta", "Caretta Üreme Alanı"),
]

_BEACH_ACCESSIBILITY_FIELDS = [
    ("ContentPlaceHolder1_lblPlajda", "Plajda Engelli WC"),
    ("ContentPlaceHolder1_lblTesisde", "Tesiste Engelli WC"),
    ("ContentPlaceHolder1_lblRampa", "Rampa"),
    ("ContentPlaceHolder1_lblEngelliSezlong", "Engelli Şezlongu"),
    ("ContentPlaceHolder1_lblEngelliSemsiye", "Engelli Şemsiyesi"),
    ("ContentPlaceHolder1_lblAsansor", "İskeleden Asansör İle Denize Giriş"),
    ("ContentPlaceHolder1_lblRampaTutamak", "Rampa ve Tutamak İle Denize Giriş"),
    ("ContentPlaceHolder1_lblYuzebilenSezlong", "Denizde Yüzebilen Şezlong"),
    ("ContentPlaceHolder1_lblGormeEngelli", "Görme Engelli Denize Ulaşım"),
]

_BEACH_CERTIFICATION_FIELDS = [
    ("ContentPlaceHolder1_lblGreenKey", "Green Key"),
    ("ContentPlaceHolder1_lblIso9001", "ISO 9001"),
    ("ContentPlaceHolder1_lblIso22000", "ISO 22000"),
    ("ContentPlaceHolder1_lblIso14001", "ISO 14001"),
    ("ContentPlaceHolder1_lblIso10002", "ISO 10002"),
    ("ContentPlaceHolder1_lbliso45001", "ISO 45001"),
    ("ContentPlaceHolder1_lblSTS", "Sürdürülebilir Turizm Sertifikası"),
    ("ContentPlaceHolder1_lblGSTC", "GSTC"),
    ("ContentPlaceHolder1_lblTravelLife", "Travelife"),
    ("ContentPlaceHolder1_lblLEED", "LEED"),
    ("ContentPlaceHolder1_lblBreem", "BREEAM"),
]

_MARINA_ACCESSIBILITY_FIELDS = [
    ("ContentPlaceHolder1_lblEngelliWc", "Engelli WC"),
    ("ContentPlaceHolder1_lblEngelliDus", "Engelli Duş"),
    ("ContentPlaceHolder1_lblRampa", "Rampa"),
    ("ContentPlaceHolder1_lblYataErisim", "Yata Erişim"),
    ("ContentPlaceHolder1_lblEngelliOtopark", "Engelli Otopark"),
]

_MARINA_CERTIFICATION_FIELDS = [
    ("ContentPlaceHolder1_lblIso9001", "ISO 9001"),
    ("ContentPlaceHolder1_lblIso14001", "ISO 14001"),
]


def _clean_text(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


def _get_text(soup: BeautifulSoup, element_id: str) -> str | None:
    el = soup.find(id=element_id)
    if el is None:
        return None
    text = _clean_text(el.get_text(" ", strip=True))
    return text or None


def _parse_bool(value: str | None) -> bool | None:
    if value is None:
        return None
    normalized = value.strip().lower()
    if normalized in ("var", "evet"):
        return True
    if normalized in ("yok", "hayır", "hayir"):
        return False
    return None


def _parse_float(value: str | None) -> float | None:
    if value is None:
        return None
    cleaned = value.strip().replace(",", ".")
    try:
        return float(cleaned)
    except ValueError:
        return None


def _parse_int(value: str | None) -> int | None:
    if value is None:
        return None
    cleaned = value.strip()
    return int(cleaned) if cleaned.isdigit() else None


def _parse_award_years(value: str | None) -> list[int]:
    if not value:
        return []
    return sorted({int(y) for y in _YEAR_PATTERN.findall(value)})


def _collect_present_flags(
    soup: BeautifulSoup, field_specs: list[tuple[str, str]]
) -> list[str]:
    present: list[str] = []
    for element_id, label in field_specs:
        if _parse_bool(_get_text(soup, element_id)) is True:
            present.append(label)
    return present


def _extract_images(soup: BeautifulSoup) -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()
    for i in range(1, 7):
        img = soup.find(id=f"ContentPlaceHolder1_Image{i}")
        if img is None:
            continue
        src = (img.get("src") or "").strip()
        if not src:
            continue
        full_url = urljoin(BASE_URL, src)
        if full_url not in seen:
            seen.add(full_url)
            urls.append(full_url)
    return urls


def _extract_marker_coords(html: str) -> tuple[float | None, float | None]:
    match = _MARKERS_PATTERN.search(html)
    if match is None:
        return None, None
    try:
        markers = json.loads(match.group(1))
    except json.JSONDecodeError:
        return None, None
    if not markers:
        return None, None
    first = markers[0]
    lat = first.get("Lat")
    lng = first.get("Lng")
    return (
        float(lat) if lat is not None else None,
        float(lng) if lng is not None else None,
    )


def parse_beach_detail_html(html: str, index_row: dict[str, str]) -> dict:
    soup = BeautifulSoup(html, "lxml")

    lat, lng = _extract_marker_coords(html)
    if lat is None:
        lat = _parse_float(index_row.get("latitude"))
    if lng is None:
        lng = _parse_float(index_row.get("longitude"))

    beach_name = (
        _get_text(soup, "ContentPlaceHolder1_lblPlajAdi1")
        or _get_text(soup, "ContentPlaceHolder1_lblPlajAdi2")
        or _clean_text(index_row.get("beach_name", ""))
    )

    return {
        "beach_id": int(index_row["beach_id"]),
        "beach_name": beach_name,
        "province": _get_text(soup, "ContentPlaceHolder1_lblPlajIl"),
        "district": _get_text(soup, "ContentPlaceHolder1_lblPlajIlce"),
        "town": _get_text(soup, "ContentPlaceHolder1_lblPlajBelde"),
        "latitude": lat,
        "longitude": lng,
        "beach_type": _get_text(soup, "ContentPlaceHolder1_lblPlajTip"),
        "is_facility_beach": _parse_bool(
            _get_text(soup, "ContentPlaceHolder1_lblTesisPlaji")
        ),
        "is_seafront": _parse_bool(
            _get_text(soup, "ContentPlaceHolder1_lblDenizeSifir")
        ),
        "beach_access": _get_text(soup, "ContentPlaceHolder1_lblPlajErisim"),
        "beach_length": _get_text(soup, "ContentPlaceHolder1_lblPlajUzunluk"),
        "beach_width": _get_text(soup, "ContentPlaceHolder1_lblPlajGenislik"),
        "surface_types": _collect_present_flags(soup, _BEACH_SURFACE_FIELDS),
        "activities": _collect_present_flags(soup, _BEACH_ACTIVITY_FIELDS),
        "has_sensitive_area_link": _parse_bool(
            _get_text(soup, "ContentPlaceHolder1_lblHassasAlanBaglanti")
        ),
        "sensitive_areas": _collect_present_flags(soup, _BEACH_SENSITIVE_AREA_FIELDS),
        "accessibility_features": _collect_present_flags(
            soup, _BEACH_ACCESSIBILITY_FIELDS
        ),
        "certifications": _collect_present_flags(soup, _BEACH_CERTIFICATION_FIELDS),
        "other_certifications": _get_text(soup, "ContentPlaceHolder1_lblSertifikaDiger"),
        "other_info": _get_text(soup, "ContentPlaceHolder1_lblPlajBilgiDiger"),
        "airport_distance": _get_text(soup, "ContentPlaceHolder1_lblHavaAliniUzaklik"),
        "city_center_distance": _get_text(
            soup, "ContentPlaceHolder1_lblSehirMerkezineUzaklik"
        ),
        "city_center_travel_time": _get_text(
            soup, "ContentPlaceHolder1_lblSMUlasimSuresi"
        ),
        "has_public_transport": _parse_bool(
            _get_text(soup, "ContentPlaceHolder1_lblTopluTasima")
        ),
        "award_years": _parse_award_years(
            _get_text(soup, "ContentPlaceHolder1_lblYillar")
        ),
        "season_range": _get_text(soup, "ContentPlaceHolder1_lblSezonAraligi"),
        "operator_organization": _get_text(
            soup, "ContentPlaceHolder1_lblYerelSorumluKurulus"
        ),
        "website": _get_text(soup, "ContentPlaceHolder1_lblPlajWeb"),
        "email": _get_text(soup, "ContentPlaceHolder1_lblPlajMail"),
        "phone": _get_text(soup, "ContentPlaceHolder1_lblPlajTel"),
        "fax": _get_text(soup, "ContentPlaceHolder1_lblPlajFaks"),
        "image_urls": _extract_images(soup),
        "detail_url": (index_row.get("detail_url") or "").strip(),
    }


def parse_marina_detail_html(html: str, index_row: dict[str, str]) -> dict:
    soup = BeautifulSoup(html, "lxml")

    marina_name = (
        _get_text(soup, "ContentPlaceHolder1_lblMarinaAdi1")
        or _get_text(soup, "ContentPlaceHolder1_lblMarinaAdi2")
        or _clean_text(index_row.get("marina_name", ""))
    )

    has_anchor = _parse_bool(_get_text(soup, "ContentPlaceHolder1_lblCipa"))
    has_gold_anchor = _parse_bool(_get_text(soup, "ContentPlaceHolder1_lblAltinCipa"))

    return {
        "marina_id": int(index_row["marina_id"]),
        "marina_name": marina_name,
        "operator_name": _get_text(soup, "ContentPlaceHolder1_lblMarinaisletme"),
        "province": _get_text(soup, "ContentPlaceHolder1_lblMarinaIl"),
        "district": _get_text(soup, "ContentPlaceHolder1_lblMarinaIlce"),
        "town": _get_text(soup, "ContentPlaceHolder1_lblMarinaBelde"),
        "latitude": _parse_float(_get_text(soup, "ContentPlaceHolder1_lblMarinaLat")),
        "longitude": _parse_float(_get_text(soup, "ContentPlaceHolder1_lblMarinaLong")),
        "berth_capacity_sea": _parse_int(
            _get_text(soup, "ContentPlaceHolder1_lblDenizde")
        ),
        "berth_capacity_land": _parse_int(
            _get_text(soup, "ContentPlaceHolder1_lblKarada")
        ),
        "anchor_rating": (
            _parse_int(_get_text(soup, "ContentPlaceHolder1_lblCipaDerece"))
            if has_anchor
            else None
        ),
        "gold_anchor_rating": (
            _parse_int(_get_text(soup, "ContentPlaceHolder1_lblAltinCipaDerece"))
            if has_gold_anchor
            else None
        ),
        "accessibility_features": _collect_present_flags(
            soup, _MARINA_ACCESSIBILITY_FIELDS
        ),
        "certifications": _collect_present_flags(soup, _MARINA_CERTIFICATION_FIELDS),
        "other_certifications": _get_text(soup, "ContentPlaceHolder1_lblSertifikaDiger"),
        "award_years": _parse_award_years(
            _get_text(soup, "ContentPlaceHolder1_lblYillar")
        ),
        "season_range": _get_text(soup, "ContentPlaceHolder1_lblSezonAraligi"),
        "website": _get_text(soup, "ContentPlaceHolder1_lblMarinaWeb"),
        "email": _get_text(soup, "ContentPlaceHolder1_lblMarinaMail"),
        "phone": _get_text(soup, "ContentPlaceHolder1_lblMarinaTel"),
        "fax": _get_text(soup, "ContentPlaceHolder1_lblMarinaFaks"),
        "image_urls": _extract_images(soup),
        "detail_url": (index_row.get("detail_url") or "").strip(),
    }


def _prepare_entity(
    index_path,
    id_column: str,
    path_builder,
    parser,
    output_path,
) -> tuple[int, list[str]]:
    if not index_path.is_file():
        raise FileNotFoundError(
            f"{index_path} does not exist. Please run prepare_index.py first."
        )

    records: list[dict] = []
    errors: list[str] = []

    with open(index_path, "r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            entity_id = (row.get(id_column) or "").strip()
            html_path = path_builder(entity_id)
            if not html_path.is_file():
                errors.append(
                    f"Missing detail HTML for {id_column}={entity_id}: {html_path}"
                )
                continue

            try:
                html = html_path.read_text(encoding="utf-8")
                records.append(parser(html, row))
            except (OSError, ValueError) as e:
                errors.append(f"Error parsing '{html_path}': {e}")

    if not records:
        raise ValueError(f"No records were parsed for '{output_path.name}'.")

    with open(output_path, "w", encoding="utf-8") as out:
        out.writelines(
            json.dumps(record, ensure_ascii=False) + "\n" for record in records
        )

    return len(records), errors


def prepare() -> dict[str, tuple[int, list[str]]]:
    results = {
        "beaches": _prepare_entity(
            BEACHES_INDEX_PATH,
            "beach_id",
            beach_detail_path,
            parse_beach_detail_html,
            BEACHES_OUTPUT_PATH,
        ),
        "marinas": _prepare_entity(
            MARINAS_INDEX_PATH,
            "marina_id",
            marina_detail_path,
            parse_marina_detail_html,
            MARINAS_OUTPUT_PATH,
        ),
    }

    award_years: list[int] = []
    for output_path in (BEACHES_OUTPUT_PATH, MARINAS_OUTPUT_PATH):
        if output_path.is_file():
            for line in output_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                rec = json.loads(line)
                award_years.extend(rec.get("award_years") or [])

    max_year = max(award_years) if award_years else None
    write_metadata(
        PROCESSED_DATA_DIR / "blue_flag.meta.json",
        DatasetMetadata(
            source_id="turcev_blue_flag",
            source_url="https://www.mavibayrak.org.tr/tr/",
            retrieved_at=infer_retrieved_at(
                (DATA_DIR / "generated" / "downloads").rglob("*")
            ),
            prepared_at=utc_now(),
            dataset_updated_at=str(max_year) if max_year is not None else None,
            dataset_updated_at_source="max_award_year" if max_year is not None else None,
        ),
    )

    return results


if __name__ == "__main__":
    print(f"Preparing TÜRÇEV Blue Flag datasets to '{PROCESSED_DATA_DIR}'...")
    results = prepare()
    for entity, (count, errors) in results.items():
        for error in errors:
            print(error)
        print(f"  {entity}: saved {count} records ({len(errors)} error(s))")
    print("Done!")
