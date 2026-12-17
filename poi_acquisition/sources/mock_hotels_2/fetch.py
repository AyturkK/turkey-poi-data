from __future__ import annotations

import csv

from poi_acquisition.metadata import (
    DatasetMetadata,
    RecordUpdateInfo,
    utc_now,
    write_metadata,
)

from ._paths import DATA_DIR

SOURCE_ID = "mock_hotels_2"
MOCK_SOURCE_URL = "https://example2.com/datasets/mock_hotels_2.csv"

DOWNLOADS_DIR = DATA_DIR / "generated" / "downloads"
DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
DOWNLOADED_FILE_PATH = DOWNLOADS_DIR / "mock_hotels_2.csv"
DOWNLOAD_METADATA_PATH = DOWNLOADS_DIR / "mock_hotels_2.meta.json"

MOCK_HOTELS_2: list[dict[str, str | int | float]] = [
    # 2 records matching specific-date hotels from mock_hotels (hotel_016, hotel_017)
    # with only one field changed (star_rating).
    {"hotel_id": "m2_001", "hotel_name": "Safranbolu Eski Konak", "province": "Karabük", "district": "Safranbolu", "star_rating": 4, "latitude": 41.2463, "longitude": 32.6942, "phone": ""},
    {"hotel_id": "m2_002", "hotel_name": "Mardin Taş Teras Otel", "province": "Mardin", "district": "Artuklu", "star_rating": 5, "latitude": 37.3129, "longitude": 40.7339, "phone": ""},
    # 5 records identical to mock_hotels (hotel_001 .. hotel_005).
    {"hotel_id": "m2_003", "hotel_name": "Boğaz Konak Otel", "province": "İstanbul", "district": "Beşiktaş", "star_rating": 5, "latitude": 41.0422, "longitude": 29.0083, "phone": ""},
    {"hotel_id": "m2_004", "hotel_name": "Sultanahmet Tarihi Palas", "province": "İstanbul", "district": "Fatih", "star_rating": 4, "latitude": 41.0068, "longitude": 28.9769, "phone": ""},
    {"hotel_id": "m2_005", "hotel_name": "Lara Kıyı Resort", "province": "Antalya", "district": "Muratpaşa", "star_rating": 5, "latitude": 36.8562, "longitude": 30.8487, "phone": ""},
    {"hotel_id": "m2_006", "hotel_name": "Kemer Çamlık Otel", "province": "Antalya", "district": "Kemer", "star_rating": 4, "latitude": 36.5979, "longitude": 30.5606, "phone": ""},
    {"hotel_id": "m2_007", "hotel_name": "Bodrum Beyaz Evler", "province": "Muğla", "district": "Bodrum", "star_rating": 4, "latitude": 37.0344, "longitude": 27.4305, "phone": ""},
    # 3 records matching mock_hotels (hotel_006 .. hotel_008) with some differing fields.
    {"hotel_id": "m2_008", "hotel_name": "Ölüdeniz Lagün Otel", "province": "Muğla", "district": "Fethiye", "star_rating": 5, "latitude": 36.5498, "longitude": 29.1162, "phone": ""},
    {"hotel_id": "m2_009", "hotel_name": "Alaçatı Taş Konak Butik Otel", "province": "İzmir", "district": "Çeşme", "star_rating": 4, "latitude": 38.2836, "longitude": 26.3770, "phone": ""},
    {"hotel_id": "m2_010", "hotel_name": "Kordon Şehir Oteli", "province": "İzmir", "district": "Alsancak", "star_rating": 4, "latitude": 38.4321, "longitude": 27.1374, "phone": ""},
    # 10 brand-new hotel records not present in mock_hotels.
    {"hotel_id": "m2_011", "hotel_name": "Troya Sahil Otel", "province": "Çanakkale", "district": "Merkez", "star_rating": 4, "latitude": 40.1553, "longitude": 26.4142, "phone": ""},
    {"hotel_id": "m2_012", "hotel_name": "Selimiye Meydan Oteli", "province": "Edirne", "district": "Merkez", "star_rating": 3, "latitude": 41.6781, "longitude": 26.5594, "phone": ""},
    {"hotel_id": "m2_013", "hotel_name": "Mevlana Konaklama Evi", "province": "Konya", "district": "Karatay", "star_rating": 4, "latitude": 37.8707, "longitude": 32.5050, "phone": ""},
    {"hotel_id": "m2_014", "hotel_name": "Balıklıgöl Taş Otel", "province": "Şanlıurfa", "district": "Eyyübiye", "star_rating": 4, "latitude": 37.1476, "longitude": 38.7848, "phone": ""},
    {"hotel_id": "m2_015", "hotel_name": "Van Gölü Panorama Otel", "province": "Van", "district": "Edremit", "star_rating": 5, "latitude": 38.4237, "longitude": 43.2584, "phone": ""},
    {"hotel_id": "m2_016", "hotel_name": "Ayder Çamlıhemşin Bungalov", "province": "Rize", "district": "Çamlıhemşin", "star_rating": 3, "latitude": 40.9536, "longitude": 41.1032, "phone": ""},
    {"hotel_id": "m2_017", "hotel_name": "Ilgaz Dağ Oteli", "province": "Kastamonu", "district": "Merkez", "star_rating": 4, "latitude": 41.0738, "longitude": 33.7327, "phone": ""},
    {"hotel_id": "m2_018", "hotel_name": "Palandöken Zirve Otel", "province": "Erzurum", "district": "Palandöken", "star_rating": 5, "latitude": 39.8529, "longitude": 41.2816, "phone": ""},
    {"hotel_id": "m2_019", "hotel_name": "Kızkalesi Kıyı Oteli", "province": "Mersin", "district": "Erdemli", "star_rating": 3, "latitude": 36.4622, "longitude": 34.1489, "phone": ""},
    {"hotel_id": "m2_020", "hotel_name": "Antakya Avlu Butik Otel", "province": "Hatay", "district": "Antakya", "star_rating": 4, "latitude": 36.2021, "longitude": 36.1604, "phone": ""},
    # 3 records intentionally overlapping real ktb_tourism_facilities entries (adding coords/phone).
    {"hotel_id": "m2_021", "hotel_name": "Infinity By Yelken Hotel", "province": "Aydın", "district": "Kuşadası", "star_rating": 5, "latitude": 37.8404, "longitude": 27.2537, "phone": "+90 256 618 15 15"},
    {"hotel_id": "m2_022", "hotel_name": "Villa Polonez Restoran & Otel", "province": "İstanbul", "district": "Beykoz", "star_rating": 4, "latitude": 41.1128, "longitude": 29.2115, "phone": "+90 216 432 31 00"},
    {"hotel_id": "m2_023", "hotel_name": "Kasap'ın Mutfağı", "province": "Kocaeli", "district": "Başiskele", "star_rating": 0, "latitude": 40.7132, "longitude": 29.9321, "phone": "+90 262 343 20 20"},
    # 1 negative-trap record: similar name in same district as hotel_001 but ~2.6 km away (must NOT merge).
    {"hotel_id": "m2_024", "hotel_name": "Boğaz Konak Pansiyon", "province": "İstanbul", "district": "Beşiktaş", "star_rating": 2, "latitude": 41.0645, "longitude": 29.0190, "phone": ""},
]

# Sparse record-level update dates for overlapping test cases:
# m2_001 is newer than mock_hotels/hotel_016 (2025-09-10 vs 2024-06-15),
# m2_002 is older than mock_hotels/hotel_017 (2023-05-01 vs 2023-11-02),
# m2_021..m2_023 carry explicit record dates for real-source fusion testing.
SPARSE_RECORD_UPDATES: dict[str, RecordUpdateInfo] = {
    "m2_001": RecordUpdateInfo(
        record_updated_at="2025-09-10",
        record_updated_at_source="partner_feed_updated_at",
    ),
    "m2_002": RecordUpdateInfo(
        record_updated_at="2023-05-01",
        record_updated_at_source="partner_feed_updated_at",
    ),
    "m2_021": RecordUpdateInfo(
        record_updated_at="2026-06-01",
        record_updated_at_source="partner_feed_updated_at",
    ),
    "m2_022": RecordUpdateInfo(
        record_updated_at="2026-09-15",
        record_updated_at_source="partner_feed_updated_at",
    ),
    "m2_023": RecordUpdateInfo(
        record_updated_at="2026-08-20",
        record_updated_at_source="partner_feed_updated_at",
    ),
}


def fetch() -> int:
    """Generate mock_hotels_2.csv and its sidecar provenance metadata."""
    retrieved_at = utc_now()

    fieldnames = list(MOCK_HOTELS_2[0].keys())
    with open(DOWNLOADED_FILE_PATH, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(MOCK_HOTELS_2)

    metadata = DatasetMetadata(
        source_id=SOURCE_ID,
        source_url=MOCK_SOURCE_URL,
        retrieved_at=retrieved_at,
        prepared_at=None,
        dataset_updated_at="2026-11-15",
        dataset_updated_at_source="partner_feed_release_date",
        records=SPARSE_RECORD_UPDATES,
    )
    write_metadata(DOWNLOAD_METADATA_PATH, metadata)

    return len(MOCK_HOTELS_2)


if __name__ == "__main__":
    print(f"Generating mock hotels 2 dataset to '{DOWNLOADED_FILE_PATH}'...")
    count = fetch()
    print(f"Saved {count} records to '{DOWNLOADED_FILE_PATH}'.")
    print(f"Saved metadata to '{DOWNLOAD_METADATA_PATH}'.")
