from __future__ import annotations

import re
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests
from bs4 import BeautifulSoup

from poi_acquisition.metadata import (
    DatasetMetadata,
    parse_http_datetime,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR

SOURCE_ID = "tssf_diving_centers"
SERVICE_URL = (
    "https://www.turkiye.gov.tr/"
    "tssf-yetkili-dalis-cankurtarma-merkezi-ve-egitmen-bilgileri-sorgulama"
)
CENTER_TYPE = "DALIŞ"
USER_AGENT = "Mozilla/5.0 (compatible; TurkeyPOIDataCollector/1.0)"

DOWNLOADS_DIR = DATA_DIR / "generated" / "downloads"
PAGES_DIR = DOWNLOADS_DIR / "pages"
DETAILS_DIR = DOWNLOADS_DIR / "details"
PAGES_DIR.mkdir(parents=True, exist_ok=True)
DETAILS_DIR.mkdir(parents=True, exist_ok=True)

FORM_HTML_PATH = PAGES_DIR / "search_form.html"
LIST_HTML_PATH = PAGES_DIR / "diving_centers_list.html"
DOWNLOAD_METADATA_PATH = PAGES_DIR / "diving_centers_list.meta.json"

_REGISTRY_ID_PATTERN = re.compile(r"^\d+$")


def center_detail_path(registry_id: int | str) -> Path:
    return DETAILS_DIR / f"center_{registry_id}.html"


def _write_bytes_atomically(file_path: Path, content: bytes) -> None:
    file_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = file_path.with_suffix(file_path.suffix + ".tmp")
    try:
        temp_path.write_bytes(content)
        temp_path.replace(file_path)
    finally:
        temp_path.unlink(missing_ok=True)


def _open_query_session(max_attempts: int = 3) -> tuple[requests.Session, bytes, requests.Response]:
    """Open an e-Devlet session and submit the nationwide DALIŞ centers query."""
    last_error: Exception | None = None

    for attempt in range(1, max_attempts + 1):
        session = requests.Session()
        session.headers.update({"User-Agent": USER_AGENT})
        try:
            form_resp = session.get(SERVICE_URL, timeout=30)
            form_resp.raise_for_status()
            form_soup = BeautifulSoup(form_resp.text, "lxml")
            token_input = form_soup.find("input", {"name": "token"})
            if token_input is None or not token_input.get("value"):
                raise ValueError("Could not find CSRF token on public TSSF e-Devlet form.")

            list_resp = session.post(
                f"{SERVICE_URL}?submit",
                data={
                    "egitimMerkeziTipi": CENTER_TYPE,
                    "uzmanlik": "",
                    "sehir": "",
                    "token": token_input["value"],
                    "submit_button": "Sorgula",
                },
                timeout=30,
            )
            list_resp.raise_for_status()
            list_soup = BeautifulSoup(list_resp.text, "lxml")
            if list_soup.find("table", id="egitimMerkeziListe") is not None:
                return session, form_resp.content, list_resp

            last_error = ValueError(
                f"TSSF backend did not return results table on attempt {attempt}."
            )
        except (requests.RequestException, ValueError) as exc:
            last_error = exc

        session.close()
        if attempt < max_attempts:
            time.sleep(1.5 * attempt)

    raise RuntimeError(
        f"Failed to query TSSF diving centers after {max_attempts} attempts: {last_error}"
    )


def _parse_list_targets(html: str) -> list[tuple[int, str]]:
    """Return (session_row_index, registry_id) pairs from the listing HTML."""
    soup = BeautifulSoup(html, "lxml")
    table = soup.find("table", id="egitimMerkeziListe")
    if table is None:
        raise ValueError("Could not find '<table id=\"egitimMerkeziListe\">' in listing HTML.")

    targets: list[tuple[int, str]] = []
    tbody = table.find("tbody") or table
    for tr in tbody.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) < 2:
            continue
        registry_id = tds[0].get_text(strip=True)
        if not _REGISTRY_ID_PATTERN.match(registry_id):
            continue

        detail_link = next(
            (
                a
                for a in tr.find_all("a", href=True)
                if "merkez=Detay" in a["href"]
            ),
            None,
        )
        if detail_link is None:
            continue

        idx_vals = parse_qs(urlparse(detail_link["href"]).query).get("index", [])
        if not idx_vals or not idx_vals[0].isdigit():
            continue

        targets.append((int(idx_vals[0]), registry_id))

    return targets


def _is_valid_detail_html(content: bytes) -> bool:
    text = content.decode("utf-8", errors="replace")
    return "Eğitim Merkezi Bilgileri" in text and "<dl" in text


def fetch(
    force: bool = False,
    delay_seconds: float = 0.12,
) -> tuple[int, int, list[str]]:
    """Fetch the TSSF diving centers list and all session-bound detail pages.

    Returns (downloaded_details, skipped_details, errors).
    """
    session, form_bytes, list_resp = _open_query_session()
    try:
        retrieved_at = utc_now()
        _write_bytes_atomically(FORM_HTML_PATH, form_bytes)
        _write_bytes_atomically(LIST_HTML_PATH, list_resp.content)

        dataset_updated_at = parse_http_datetime(list_resp.headers.get("Last-Modified"))
        dataset_updated_at_source = (
            "http_last_modified" if dataset_updated_at is not None else None
        )
        write_metadata(
            DOWNLOAD_METADATA_PATH,
            DatasetMetadata(
                source_id=SOURCE_ID,
                source_url=SERVICE_URL,
                retrieved_at=retrieved_at,
                dataset_updated_at=dataset_updated_at,
                dataset_updated_at_source=dataset_updated_at_source,
            ),
        )

        targets = _parse_list_targets(list_resp.text)
        downloaded = 0
        skipped = 0
        errors: list[str] = []

        for row_index, registry_id in targets:
            detail_path = center_detail_path(registry_id)
            if (
                not force
                and detail_path.is_file()
                and _is_valid_detail_html(detail_path.read_bytes())
            ):
                skipped += 1
                continue

            detail_url = f"{SERVICE_URL}?merkez=Detay&index={row_index}"
            try:
                resp = session.get(detail_url, timeout=30)
                resp.raise_for_status()
                if not _is_valid_detail_html(resp.content):
                    # Re-open query session once if e-Devlet invalidated session state.
                    session.close()
                    session, _, _ = _open_query_session()
                    resp = session.get(detail_url, timeout=30)
                    resp.raise_for_status()
                    if not _is_valid_detail_html(resp.content):
                        errors.append(
                            f"Invalid detail response for registry_id={registry_id} (index={row_index})"
                        )
                        continue

                _write_bytes_atomically(detail_path, resp.content)
                downloaded += 1
                if delay_seconds > 0:
                    time.sleep(delay_seconds)
            except (requests.RequestException, RuntimeError) as exc:
                errors.append(
                    f"Error fetching detail for registry_id={registry_id}: {exc}"
                )

        return downloaded, skipped, errors
    finally:
        session.close()


if __name__ == "__main__":
    print(f"Fetching TSSF Diving Centers from '{SERVICE_URL}'...")
    downloaded, skipped, errors = fetch()
    for error in errors:
        print(error)
    print(
        f"Done! Detail pages — downloaded: {downloaded}, skipped: {skipped}, errors: {len(errors)}."
    )
