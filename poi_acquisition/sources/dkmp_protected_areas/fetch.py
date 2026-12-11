import requests

from ._paths import DATA_DIR

BASE_URL = (
    "https://cdniys.tarimorman.gov.tr/api/File/GetGaleriFile/482/DosyaGaleri/9831/"
)

FILE_NAMES = {
    "national_parks": "tablo_9_milli_park_2025.xlsx",
    "nature_parks": "tablo_12_tabiat_parki_2025.xlsx",
    "natural_monuments": "tablo_11_tabiat_aniti_2025.xlsx",
    "ramsar_sites": "tablo_3_ramsar_alani_2025.xls",
    "national_wetlands": "tablo_6_ulusal_oneme_haiz_sulak_alan_2025.xls",
    "local_wetlands": "tablo_8_mahalli_oneme_haiz_sulak_alan_2025.xlsx",
}

DOWNLOADS_DIR = DATA_DIR / "generated" / "downloads"

if __name__ == "__main__":
    DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
    
    for file_name in FILE_NAMES.values():
        url = BASE_URL + file_name
        
        response = requests.get(url)
        
        if response.status_code == 200:
            file_path = DOWNLOADS_DIR / file_name
            with open(file_path, "wb") as f:
                f.write(response.content)
            print(f"Downloaded {file_name} to {file_path}")
        else:
            print(f"Failed to download {file_name}. Status code: {response.status_code}")

