import requests

from ._paths import DATA_DIR

BASE_URL = "https://www.mavibayrak.org.tr/turkiye/"
HOMEPAGE_URL = f"{BASE_URL}anasayfa.aspx"
MARINAS_LIST_URL = f"{BASE_URL}marinalar_liste.aspx"

PAGES_DIR = DATA_DIR / "generated" / "downloads" / "pages"
PAGES_DIR.mkdir(parents=True, exist_ok=True)

HOMEPAGE_HTML_PATH = PAGES_DIR / "anasayfa.html"
MARINAS_LIST_HTML_PATH = PAGES_DIR / "marinalar_liste.html"


def _download(
    session: requests.Session,
    url: str,
    file_path,
    force: bool = False,
) -> bool:
    """Download a page and save it atomically."""

    if not force and file_path.is_file():
        return False

    response = session.get(url, timeout=30)
    response.raise_for_status()

    content_type = response.headers.get("Content-Type", "")
    if "text/html" not in content_type.lower():
        raise ValueError(f"Expected HTML from {url}, got {content_type!r}")

    temp_path = file_path.with_suffix(file_path.suffix + ".tmp")

    try:
        temp_path.write_bytes(response.content)
        temp_path.replace(file_path)
    finally:
        temp_path.unlink(missing_ok=True)

    return True


def fetch(force: bool = False) -> dict[str, bool]:
    """Download TÜRÇEV Blue Flag index pages."""

    with requests.Session() as session:
        session.headers.update(
            {"User-Agent": ("Mozilla/5.0 (compatible; BlueFlagDataCollector/1.0)")}
        )

        return {
            "anasayfa": _download(
                session,
                HOMEPAGE_URL,
                HOMEPAGE_HTML_PATH,
                force,
            ),
            "marinalar_liste": _download(
                session,
                MARINAS_LIST_URL,
                MARINAS_LIST_HTML_PATH,
                force,
            ),
        }


if __name__ == "__main__":
    print(f"Fetching TÜRÇEV pages to '{PAGES_DIR}'...")

    results = fetch()

    for name, downloaded in results.items():
        status = "downloaded" if downloaded else "skipped (existing)"
        print(f"  {name}: {status}")

    print("Done!")
