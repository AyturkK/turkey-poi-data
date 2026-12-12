from ._paths import DATA_DIR

PAGE_URL = "https://kvmgm.ktb.gov.tr/tr-44395/dunya-miras-gecici-listesi.html"

DOWNLOADS_DIR = DATA_DIR / "generated" / "downloads"
DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
DOWNLOADED_FILE_PATH = DOWNLOADS_DIR / "dunya_miras_gecici_listesi.html"


def fetch() -> None:
    import requests

    response = requests.get(PAGE_URL, timeout=30)
    response.raise_for_status()

    DOWNLOADED_FILE_PATH.write_bytes(response.content)


if __name__ == "__main__":
    print(
        f"Fetching KTB UNESCO Tentative List page from '{PAGE_URL}' to '{DOWNLOADED_FILE_PATH}'..."
    )
    fetch()
    print(f"Done! Data saved to '{DOWNLOADED_FILE_PATH}'.")
