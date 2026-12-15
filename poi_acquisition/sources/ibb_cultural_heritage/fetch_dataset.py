import json
import time
from pathlib import Path

import requests
from shapely.geometry import mapping, shape

from poi_acquisition.metadata import (
    DatasetMetadata,
    utc_now,
    write_metadata,
)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
assert PROJECT_ROOT.name == "graduation_project_data"

# İBB Kültür Varlıkları FeatureServer
BASE_URL = (
    "https://kulturenvanteri.ibb.gov.tr/"
    "server/rest/services/Hosted/"
    "env_TESCILLI_SHP/FeatureServer/0"
)

QUERY_URL = BASE_URL + "/query"

PAGE_SIZE = 2000
OUTPUT_FILE = PROJECT_ROOT / "data" / "sources" / "ibb_cultural_heritage" / "generated" / "ibb_cultural_heritage.geojson"

# --------------------------------------------------
# 1. Toplam kayıt sayısını öğren
# --------------------------------------------------

count_params = {"where": "1=1", "returnCountOnly": "true", "f": "json"}

response = requests.get(QUERY_URL, params=count_params, timeout=120)
response.raise_for_status()

count_data = response.json()

if "error" in count_data:
    raise Exception(count_data["error"])

total_count = count_data["count"]

print("Sunucudaki toplam kayıt:", total_count)

# --------------------------------------------------
# 2. Tüm kayıtları sayfalama ile indir
# --------------------------------------------------

offset = 0
all_pois = []
all_fids = set()

session = requests.Session()

while True:
    params = {
        "where": "1=1",
        "outFields": "*",
        "returnGeometry": "true",
        "outSR": 4326,
        "f": "geojson",
        "resultRecordCount": PAGE_SIZE,
        "resultOffset": offset,
        "orderByFields": "fid ASC",
    }

    response = session.get(QUERY_URL, params=params, timeout=120)

    response.raise_for_status()

    data = response.json()

    if "error" in data:
        raise Exception(data["error"])

    features = data.get("features", [])

    if not features:
        break

    for feature in features:
        geom = feature.get("geometry")

        if not geom:
            continue

        properties = feature.get("properties", {})

        fid = properties.get("fid")

        if fid is not None:
            all_fids.add(fid)

        # Geometriyi temsilî POI noktasına dönüştür
        point = shape(geom).representative_point()

        all_pois.append(
            {"type": "Feature", "geometry": mapping(point), "properties": properties}
        )

    offset += len(features)

    print(f"İndirilen: {offset}/{total_count} (%{offset / total_count * 100:.2f})")

    if len(features) < PAGE_SIZE:
        break

    time.sleep(0.2)

session.close()

# --------------------------------------------------
# 3. İndirme sonuçlarını kontrol et
# --------------------------------------------------

print("\n========== İNDİRME RAPORU ==========")

print("Sunucudaki toplam kayıt:", total_count)
print("İndirilen POI:", len(all_pois))
print("Benzersiz FID:", len(all_fids))

print("Tekrarlanan kayıt:", len(all_pois) - len(all_fids))

if len(all_pois) == total_count:
    print("KAYIT SAYISI: BAŞARILI")
else:
    print("UYARI: Kayıt sayısı sunucuyla eşleşmiyor!")

if len(all_fids) == len(all_pois):
    print("FID KONTROLÜ: BAŞARILI")
else:
    print("UYARI: Tekrarlanan veya FID değeri eksik kayıt var!")

# --------------------------------------------------
# 4. GeoJSON olarak kaydet
# --------------------------------------------------

output = {"type": "FeatureCollection", "features": all_pois}

OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
    json.dump(output, f, ensure_ascii=False)

write_metadata(
    OUTPUT_FILE.with_name("ibb_cultural_heritage.meta.json"),
    DatasetMetadata(
        source_id="ibb_cultural_heritage",
        source_url=BASE_URL,
        retrieved_at=utc_now(),
        prepared_at=utc_now(),
    ),
)

print("\nİndirme tamamlandı!")
print("Dosya:", OUTPUT_FILE)
print("Toplam POI:", len(all_pois))
