# POI Development Workbench

`poi_workbench`, projedeki POI modüllerini (`poi_normalization`, `poi_quality` ve ileride eklenecek diğer modülleri) birbirinden bağımsız çalıştırmak ve ara/son çıktılarını incelemek için geliştirilmiş bir CLI aracıdır. Ana üretim akışının parçası değildir; ana modüllerin kendi servislerini ve Pydantic modellerini doğrudan tüketir.

## Kullanım

### 1. Normalization Inspector

Yalnızca ilk iki katmanı (1: Şema Eşleme, 2: Yapısal Normalizasyon) çalıştırmak:

```powershell
.\.venv\Scripts\python.exe -m poi_workbench normalization run `
    --source overture `
    --input poi_workbench/fixtures/raw/overture_cafe.json `
    --layers 1,2
```

Dört katmanın tamamını çalıştırıp JSON olarak kaydetmek:

```powershell
.\.venv\Scripts\python.exe -m poi_workbench normalization run `
    --source overture `
    --input poi_workbench/fixtures/raw/overture_cafe.json `
    --layers all `
    --output poi_workbench/output/overture_cafe_trace.json
```

OSM XML örneğiyle çalıştırmak:

```powershell
.\.venv\Scripts\python.exe -m poi_workbench normalization run `
    --source osm `
    --input poi_workbench/fixtures/raw/osm_restaurant.osm `
    --layers all
```

### 2. Quality Inspector

Tekil veya çoklu `NormalizedRecord` JSON dosyasını değerlendirmek:

```powershell
.\.venv\Scripts\python.exe -m poi_workbench quality run `
    --input poi_workbench/fixtures/normalized/cafe.json `
    --max-source-age-days 365 `
    --turkey-bounds
```

Hatalı/eksik örnek üzerinde inceleme yapıp JSON çıktı üretmek:

```powershell
.\.venv\Scripts\python.exe -m poi_workbench quality run `
    --input poi_workbench/fixtures/normalized/flawed_poi.json `
    --output poi_workbench/output/flawed_poi_quality.json
```

`normalization run --output ...` ile üretilen JSON dosyası doğrudan `quality run --input ...` girdisi olarak da verilebilir.
