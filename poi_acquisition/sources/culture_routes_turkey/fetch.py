from pathlib import Path

import requests

from ._paths import DATA_DIR

BASE_URL = "https://cultureroutesinturkey.com"
ALL_ROUTES_URL = f"{BASE_URL}/tr/tum-rotalar/"
ABOUT_URL = f"{BASE_URL}/tr/dernek-hakkinda/"

USER_AGENT = "Mozilla/5.0 (compatible; TurkeyPOIDataCollector/1.0)"

PAGES_DIR = DATA_DIR / "generated" / "downloads" / "pages"
PAGES_DIR.mkdir(parents=True, exist_ok=True)

ALL_ROUTES_HTML_PATH = PAGES_DIR / "tum_rotalar.html"
ABOUT_HTML_PATH = PAGES_DIR / "dernek_hakkinda.html"


def download_html(
    session: requests.Session,
    url: str,
    file_path: Path,
    force: bool = False,
) -> bool:
    """Download an HTML page and save it atomically."""
    if not force and file_path.is_file():
        return False

    response = session.get(url, timeout=30)
    response.raise_for_status()

    content_type = response.headers.get("Content-Type", "")
    if "text/html" not in content_type.lower():
        raise ValueError(f"Expected HTML from {url}, got {content_type!r}")

    file_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = file_path.with_suffix(file_path.suffix + ".tmp")

    try:
        temp_path.write_bytes(response.content)
        temp_path.replace(file_path)
    finally:
        temp_path.unlink(missing_ok=True)

    return True


def fetch(force: bool = False) -> dict[str, bool]:
    """Download Culture Routes Society overview and concept pages."""
    with requests.Session() as session:
        session.headers.update({"User-Agent": USER_AGENT})
        return {
            "tum_rotalar": download_html(
                session, ALL_ROUTES_URL, ALL_ROUTES_HTML_PATH, force=force
            ),
            "dernek_hakkinda": download_html(
                session, ABOUT_URL, ABOUT_HTML_PATH, force=force
            ),
        }


if __name__ == "__main__":
    print(f"Fetching Culture Routes Turkey overview pages to '{PAGES_DIR}'...")
    results = fetch()
    for name, downloaded in results.items():
        status = "downloaded" if downloaded else "skipped (existing)"
        print(f"  {name}: {status}")
    print("Done!")
