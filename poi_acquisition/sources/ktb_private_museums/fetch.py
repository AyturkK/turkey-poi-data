from poi_acquisition.metadata import (
    DatasetMetadata,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR

PAGE_URL = (
    "https://kvmgm.ktb.gov.tr/TR-135633/ozel-muzeler.html"
)

DOWNLOADS_DIR = DATA_DIR / "generated" / "downloads"
DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
DOWNLOADED_FILE_PATH = DOWNLOADS_DIR / "private_museums.csv"


if __name__ == "__main__":
    print(f"Downloading KTB Private Museums data from '{PAGE_URL}' to '{DOWNLOADED_FILE_PATH}'...")
    
    import pandas as pd

    tables = pd.read_html(PAGE_URL, header=None)

    required_columns = {"Özel Müze", "Bulunduğu İl"}

    museum_df = None

    for df in tables:
        # En az 2 satır ve 2 sütun olmalı
        if df.shape[0] < 2 or df.shape[1] < 2:
            continue

        # İlk birkaç satırda başlıkları ara
        for i in range(min(5, len(df))):
            headers = set(df.iloc[i].astype(str).str.strip())

            if required_columns.issubset(headers):
                df.columns = df.iloc[i].astype(str).str.strip()
                museum_df = df.iloc[i + 1:].reset_index(drop=True)
                break

        if museum_df is not None:
            break

    if museum_df is None:
        raise ValueError(
            f"Could not find a table with required columns: {required_columns}"
        )

    museum_df.to_csv(
        DOWNLOADED_FILE_PATH,
        index=False,
        encoding="utf-8-sig"
    )

    write_metadata(
        DOWNLOADS_DIR / "private_museums.meta.json",
        DatasetMetadata(
            source_id="ktb_private_museums",
            source_url=PAGE_URL,
            retrieved_at=utc_now(),
            prepared_at=utc_now(),
        ),
    )

    print(f"Downloaded KTB Private Museums data to '{DOWNLOADED_FILE_PATH}'.")
