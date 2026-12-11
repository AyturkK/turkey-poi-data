from pathlib import Path

from ._paths import DATA_DIR

AFFILIATED_UNITS_XLSX_URL = "https://kvmgm.ktb.gov.tr/Eklenti/155560,bagli-birim-listesi-301126xlsx.xlsx?0"
DOWNLOADS_DIR = DATA_DIR / "generated" / "downloads"
DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
DOWNLOADED_FILE_PATH = DOWNLOADS_DIR / "bagli_birim_listesi.xlsx"


def fetch():
    import requests

    response = requests.get(AFFILIATED_UNITS_XLSX_URL)
    response.raise_for_status()

    with open(DOWNLOADED_FILE_PATH, "wb") as f:
        f.write(response.content)

if __name__ == "__main__":
    print(f"Fetching KTB Museums and Archaeological Sites data from '{AFFILIATED_UNITS_XLSX_URL}' to '{DATA_DIR}'...")
    fetch()
    
    print(f"Done! Data saved to '{DATA_DIR}'.")
    
