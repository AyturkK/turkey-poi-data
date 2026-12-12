from ._paths import DATA_DIR

PAGE_URL = "https://kvmgm.ktb.gov.tr/TR-44423/dunya-miras-listesi.html"

DOWNLOADS_DIR = DATA_DIR / "generated" / "downloads"
DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
DOWNLOADED_FILE_PATH = DOWNLOADS_DIR / "dunya_miras_listesi.html"


def fetch() -> None:
    import requests

    response = requests.get(PAGE_URL, timeout=30)
    response.raise_for_status()

    DOWNLOADED_FILE_PATH.write_bytes(response.content)


def download_page(url, file_path):
    import requests

    response = requests.get(url, timeout=30)
    response.raise_for_status()

    file_path.write_bytes(response.content)
    

if __name__ == "__main__":
    print(
        f"Fetching KTB UNESCO World Heritage page from '{PAGE_URL}' to '{DOWNLOADED_FILE_PATH}'..."
    )
    fetch()
    print(f"Done! Data saved to '{DOWNLOADED_FILE_PATH}'.")
