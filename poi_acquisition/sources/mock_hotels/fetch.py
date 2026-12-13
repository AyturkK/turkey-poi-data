from __future__ import annotations

import csv

from poi_acquisition.metadata import (
    DatasetMetadata,
    RecordUpdateInfo,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR

SOURCE_ID = "mock_hotels"
MOCK_SOURCE_URL = "https://example.com/datasets/mock_hotels.csv"

DOWNLOADS_DIR = DATA_DIR / "generated" / "downloads"
DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
DOWNLOADED_FILE_PATH = DOWNLOADS_DIR / "mock_hotels.csv"
DOWNLOAD_METADATA_PATH = DOWNLOADS_DIR / "mock_hotels.meta.json"

MOCK_HOTELS: list[dict[str, str | int | float]] = [
    {"hotel_id": "hotel_001", "hotel_name": "Boğaz Konak Otel", "province": "İstanbul", "district": "Beşiktaş", "star_rating": 5, "latitude": 41.0422, "longitude": 29.0083},
    {"hotel_id": "hotel_002", "hotel_name": "Sultanahmet Tarihi Palas", "province": "İstanbul", "district": "Fatih", "star_rating": 4, "latitude": 41.0068, "longitude": 28.9769},
    {"hotel_id": "hotel_003", "hotel_name": "Lara Kıyı Resort", "province": "Antalya", "district": "Muratpaşa", "star_rating": 5, "latitude": 36.8562, "longitude": 30.8487},
    {"hotel_id": "hotel_004", "hotel_name": "Kemer Çamlık Otel", "province": "Antalya", "district": "Kemer", "star_rating": 4, "latitude": 36.5979, "longitude": 30.5606},
    {"hotel_id": "hotel_005", "hotel_name": "Bodrum Beyaz Evler", "province": "Muğla", "district": "Bodrum", "star_rating": 4, "latitude": 37.0344, "longitude": 27.4305},
    {"hotel_id": "hotel_006", "hotel_name": "Ölüdeniz Lagün Otel", "province": "Muğla", "district": "Fethiye", "star_rating": 4, "latitude": 36.5494, "longitude": 29.1157},
    {"hotel_id": "hotel_007", "hotel_name": "Alaçatı Taş Konak", "province": "İzmir", "district": "Çeşme", "star_rating": 3, "latitude": 38.2836, "longitude": 26.3770},
    {"hotel_id": "hotel_008", "hotel_name": "Kordon Şehir Oteli", "province": "İzmir", "district": "Konak", "star_rating": 4, "latitude": 38.4317, "longitude": 27.1369},
    {"hotel_id": "hotel_009", "hotel_name": "Göreme Kaya Otel", "province": "Nevşehir", "district": "Ürgüp", "star_rating": 4, "latitude": 38.6431, "longitude": 34.8289},
    {"hotel_id": "hotel_010", "hotel_name": "Uçhisar Vadi Suites", "province": "Nevşehir", "district": "Merkez", "star_rating": 5, "latitude": 38.6305, "longitude": 34.8058},
    {"hotel_id": "hotel_011", "hotel_name": "Uludağ Kar Evi", "province": "Bursa", "district": "Osmangazi", "star_rating": 4, "latitude": 40.1066, "longitude": 29.1319},
    {"hotel_id": "hotel_012", "hotel_name": "Çekirge Termal Otel", "province": "Bursa", "district": "Osmangazi", "star_rating": 5, "latitude": 40.2007, "longitude": 29.0292},
    {"hotel_id": "hotel_013", "hotel_name": "Uzungöl Yayla Konak", "province": "Trabzon", "district": "Çaykara", "star_rating": 3, "latitude": 40.6197, "longitude": 40.2939},
    {"hotel_id": "hotel_014", "hotel_name": "Çankaya Merkez Otel", "province": "Ankara", "district": "Çankaya", "star_rating": 5, "latitude": 39.9035, "longitude": 32.8597},
    {"hotel_id": "hotel_015", "hotel_name": "Pamukkale Traverten Otel", "province": "Denizli", "district": "Pamukkale", "star_rating": 4, "latitude": 37.9137, "longitude": 29.1187},
    {"hotel_id": "hotel_016", "hotel_name": "Safranbolu Eski Konak", "province": "Karabük", "district": "Safranbolu", "star_rating": 3, "latitude": 41.2463, "longitude": 32.6942},
    {"hotel_id": "hotel_017", "hotel_name": "Mardin Taş Teras Otel", "province": "Mardin", "district": "Artuklu", "star_rating": 4, "latitude": 37.3129, "longitude": 40.7339},
    {"hotel_id": "hotel_018", "hotel_name": "Gaziantep Han Butik Otel", "province": "Gaziantep", "district": "Şahinbey", "star_rating": 4, "latitude": 37.0628, "longitude": 37.3812},
    {"hotel_id": "hotel_019", "hotel_name": "Kuşadası Marina Otel", "province": "Aydın", "district": "Kuşadası", "star_rating": 5, "latitude": 37.8669, "longitude": 27.2608},
    {"hotel_id": "hotel_020", "hotel_name": "Ayvalık Zeytin Evi", "province": "Balıkesir", "district": "Ayvalık", "star_rating": 3, "latitude": 39.3193, "longitude": 26.6939},
]

# Only the last 5 records have distinct record-level update dates.
SPARSE_RECORD_UPDATES: dict[str, RecordUpdateInfo] = {
    "hotel_016": RecordUpdateInfo(
        record_updated_at="2024-06-15",
        record_updated_at_source="portal_listing_updated_at",
    ),
    "hotel_017": RecordUpdateInfo(
        record_updated_at="2023-11-02",
        record_updated_at_source="portal_listing_updated_at",
    ),
    "hotel_018": RecordUpdateInfo(
        record_updated_at="2025-02-20",
        record_updated_at_source="portal_listing_updated_at",
    ),
    "hotel_019": RecordUpdateInfo(
        record_updated_at="2022-08-10",
        record_updated_at_source="portal_listing_updated_at",
    ),
    "hotel_020": RecordUpdateInfo(
        record_updated_at="2024-12-01",
        record_updated_at_source="portal_listing_updated_at",
    ),
}


def fetch() -> int:
    """Generate the mock_hotels.csv file and its sidecar provenance metadata."""
    retrieved_at = utc_now()
    month_start = retrieved_at.date().replace(day=1).isoformat()

    fieldnames = list(MOCK_HOTELS[0].keys())
    with open(DOWNLOADED_FILE_PATH, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(MOCK_HOTELS)

    metadata = DatasetMetadata(
        source_id=SOURCE_ID,
        source_url=MOCK_SOURCE_URL,
        retrieved_at=retrieved_at,
        prepared_at=None,
        dataset_updated_at=month_start,
        dataset_updated_at_source="source_portal_release_date",
        records=SPARSE_RECORD_UPDATES,
    )
    write_metadata(DOWNLOAD_METADATA_PATH, metadata)

    return len(MOCK_HOTELS)


if __name__ == "__main__":
    print(f"Generating mock hotels dataset to '{DOWNLOADED_FILE_PATH}'...")
    count = fetch()
    print(f"Saved {count} records to '{DOWNLOADED_FILE_PATH}'.")
    print(f"Saved metadata to '{DOWNLOAD_METADATA_PATH}'.")
