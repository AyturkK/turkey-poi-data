# Türkiye POI veri toplama

Bu proje, Türkiye’de yerel özellikleri yansıtan POI kategori ağacı çalışması için yeniden üretilebilir bir başlangıç veri kümesi toplar. İlk kaynak, OpenStreetMap’in Geofabrik üzerinden sağlanan Türkiye PBF dökümüdür. OSM kapsamı değişken olabilir; POI envanteri olarak eksiksiz kabul edilmemelidir.

## Kurulum

VS Code çalışma alanı `.venv` ortamını kullanacak şekilde yapılandırılmıştır. Proje kod paketi editable modda kurulur; böylece notebook ve betikler çalışma dizininden bağımsız olarak `poi_dashboard` modüllerini bulur. Paketleri yalnızca bu ortama kurun:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Yerel arayüz

Tek tıkla başlatmak için proje klasöründeki `start_dashboard.bat` dosyasını çalıştır. Script `.venv` ortamını ve eksik paketleri hazırlar, ardından tarayıcıda paneli açar. Panel zaten açıksa yeni sunucu başlatmadan mevcut panele gider.

İstersen elle de çalıştırabilirsin:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

Tarayıcı adresi: `http://127.0.0.1:8501`.

VS Code’da `Run and Debug` menüsünden **Türkiye POI panelini çalıştır** yapılandırmasını da seçebilirsin.

## Notebook ile kaynak analizi

İlk kullanımda notebook paketlerini yalnızca proje sanal ortamına kur:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-notebook.txt
```

VS Code’da `_scratch/01_source_exploration.ipynb` dosyasını aç, kernel olarak **Python (.venv)** seç ve hücreleri sırayla çalıştır. Başlangıç hücresindeki `SOURCE_ID` değerini değiştirerek OSM, Tuzla, GeoNames veya Overture kaynağını inceleyebilirsin. En son hücre, sohbet içinde paylaşabileceğin kompakt JSON raporu üretir.

OSM ve Overture kapsamını karşılaştırmak için `notebooks/01_source_coverage_and_gaps.ipynb` dosyasını açıp aynı kernel ile çalıştır. Bu analiz mevcut büyük veri dosyalarını tarar, kaynak verilerini değiştirmez ve en son hücrede paylaşılabilir JSON raporu üretir.

OSM ve Overture kayıtları için olası aynı-POI eşleşmelerini incelemek üzere `notebooks/02_osm_overture_match_candidates.ipynb` dosyasını çalıştır. Bu analiz eşleşmeleri otomatik birleştirmez; ad veya telefon ve yakın konuma dayalı adayları, belirsizlikleri ve eşleşmeyen kayıt sayılarını raporlar.

## Kaynak kataloğu

Kaynak tanımları `data/source_registry.json`, son edinim özeti `data/source_state.json` içinde tutulur. Her dosya sürümü için bilgiyi ortak API'den al:

```python
from poi_sources import get_source, list_sources

sources = list_sources()
osm = get_source("osm_geofabrik_turkey")
```

Kaynak tanımı; tür, connector kimliği, yayıncı, kapsam, özgün URL, öncelik, güvenilirlik seviyesi, lisans ve güncelleme sıklığını içerir. Birleşik kayıt ayrıca sürümleme yöntemini, son kaynak sürümünü, edinim zamanını, checksum'ı, kayıt sayısını ve dosya varlık/boyut bilgisini verir. `register_source` / `update_source_definition` kaynak tanımlarını; `update_source_state` son edinim özetini yönetir. Edinim geçmişi Data Acquisition kapsamındadır.

Data Acquisition kapsamı ve uygulama sırası [tasarım belgesinde](docs/DATA_ACQUISITION_DESIGN.md) açıklanmıştır.

Ham kaynağı notebook veya başka bir betikten edinmek için `poi_acquisition.acquire_source` kullan. Bu çağrı ağa erişir; indirmeler yalnızca açıkça çalıştırıldığında başlar. `list_captures(source_id)` ilgili edinim manifestlerini verir.

```python
from poi_acquisition import acquire_source, list_captures

capture = acquire_source("geonames_turkey", force=True)
captures = list_captures("geonames_turkey")
```

## NVIDIA ve Tavily ile POI web ve menü araştırması

Önce proje bağımlılıklarını `.venv` ortamına kur veya güncelle:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`.env.example` dosyasını `.env` olarak kopyala ve NVIDIA/Tavily API anahtarlarını ekle. `.env` Git tarafından yok sayılır. PowerShell'de kopyalamak için:

```powershell
Copy-Item .env.example .env
```

Notebook'taki inceleme listesini oluşturduktan sonra ilk beş POI'yi araştır:

```powershell
.\.venv\Scripts\python.exe scripts\enrich_pois.py --limit 5
```

İşletme araştırması için Tavily Search ve Extract, yapılandırılmış araç çağrısı için NVIDIA NIM kullanılır. Akış `poi_enrichment` paketinde şema, girdi/çıktı, ajan ve Tavily cache modüllerine ayrılmıştır; `scripts/enrich_pois.py` yalnızca başlatıcıdır. NVIDIA modelini `.env` içindeki `NVIDIA_MODEL` ile veya `--model` seçeneğiyle değiştirebilirsin. Girdi varsayılan olarak `_scratch/menu_pilot_review.csv`, çıktı ise `data/processed/web_enrichment.jsonl` dosyasıdır. Tamamlanan POI kimlikleri atlanır; hatalı kayıtlar saklanır ve tekrar denenebilir. Arama sorguları, alınan sayfa içerikleri, kaynak URL'leri ve iddia başına kaynak bağlantıları korunur. POI başına en fazla üç yeni arama ve üç yeni sayfa çıkarımı yapılır; cache okumaları bu sınırlara sayılmaz. Başlangıç limiti beş POI'dir.

Tavily yanıtları kalıcı olarak `data/state/tavily_cache.sqlite3` içinde saklanır. Cache anahtarı endpoint ve istek argümanlarından üretilir; aynı istek varsayılan olarak cache'ten yanıtlanır. Ajan sonuçtaki `force_refresh` argümanını yalnızca önbellek eskimişse veya gerekli kanıt eksikse açabilir. Farklı arama sorgusu ayrı bir cache girdisidir. Her gerçek HTTP yanıtı, istek/yanıt UTC zamanları, endpoint, argümanlar, HTTP durumu ve yanıt gövdesiyle geçmişe eklenir; öncekiler silinmez. `tavily_tool_calls` tablosu ayrıca cache hit/miss, yenileme ve ajanın araç çağrısı zamanlarını kaydeder. API anahtarı cache'e yazılmaz.

### Ajan akışını mock araçlarla gözlemleme

Gerçek Tavily isteği yapmadan modelin POI araştırma davranışını gözlemlemek için:

```powershell
.\.venv\Scripts\python.exe scripts\observe_poi_agent.py
```

Bu komut NVIDIA modelini çağırır; arama ve sayfa içeriği araçları yerel mock yanıtlar verir ve URL'lere ağ isteği göndermez. Model bir sayfada menü bağlantısı bulursa `fetch_url_content` aracını tekrar çağırabilir. Domain-neutral oturum, SQLite saklama ve OpenAI-compatible yürütücü modülleri `poi_enrichment/chat` altında; POI bağlamı ve mock araç adaptörü ayrı modüllerdedir. Chat geçmişi `data/state/poi_chats.sqlite3` içinde chat başına saklanır. Sohbetleri görmek için `--list-chats`, kaldığı yerden devam etmek için `--chat-id <id>` kullan.

Arayüzde **Kaynakları İncele** ve **İndirme Yönetimi** ayrı sayfalardır. Hiçbir indirme veya dışa aktarma kendiliğinden başlamaz. İşlem düğmelerinden biri seçildiğinde arka plan işi başlar; ilerleme, kayıt sayısı ve son günlük satırları panelde görünür. Özet ve kategori dağılımları dosya değişmediği sürece önbellekten sunulur.

**Kaynakları İncele** sayfasında her kaynağın kategori ve kalite özeti ayrı gösterilir. Kayıtları ada, kategoriye ve kalite durumuna göre filtreleyebilir; en fazla 2.000 eşleşmeyi tabloda ve harita önizlemesinde inceleyebilirsin. Koordinat aralığı kontrolü ülke sınırı doğrulaması değildir.

**İndirme Yönetimi** sayfasından OSM, Overture Places Türkiye ve GeoNames Türkiye işlemlerini başlatabilirsin. Overture bulut sorgusu uzun sürebilir; arayüz otomatik başlatmaz ve yüzde ilerlemesi vermediğinde aşama/günlük bilgisini gösterir. GeoNames coğrafi adlar için yardımcı kaynaktır; işletme POI envanteri olarak değerlendirilmemelidir.

## Komutlar

Komutlar uzun sürebilir; bunları çalıştırmayı kullanıcı yapar.

```powershell
# Türkiye PBF'sini indirir. Kesilirse .part dosyasından devam etmeyi dener.
.\.venv\Scripts\python.exe scripts\collect_osm.py download

# İndirilmiş PBF'den POI adayı kayıtlarını dışa aktarır.
.\.venv\Scripts\python.exe scripts\collect_osm.py export
```

PBF mevcutsa indirme komutu dosyayı korur. Geofabrik’den güncel kopyayı özellikle almak için `download --force` kullanın. Büyük veri adımları birbirinden ayrıdır; böylece indirmeyi tamamladıktan sonra dışa aktarmayı ayrıca başlatabilirsiniz.

VS Code’da açık Python dosyasını `Ctrl+F5` ile çalıştırırken argümanlar için bir giriş kutusu açılır. Örneğin `collect_osm.py` dosyası açıkken `export` yazın. Birden çok argümanı boşlukla ayırın; boşluk içeren değerleri tırnak içine alın.

## Çıktılar

- `data/raw/turkey-latest.osm.pbf`: ham kaynak dosyası.
- `data/processed/poi.csv`: OSM kimliği, ad, varsa Türkçe ad, nokta koordinatı ve tüm kaynak etiketlerini içeren POI adayı kayıtları.
- `data/processed/poi_geometry.geojsonl.gz`: way çizgileri ve way/relation alan geometrileri. Özellikler OSM türü ve kimliğiyle `poi.csv` kayıtlarına bağlanır.
- `data/processed/sources/tuzla_social_facilities.csv`: Tuzla açık verisinin ortak kaynak-gözlemi şemasındaki kayıtları.
- `data/processed/sources/geonames_tr.csv`: GeoNames Türkiye coğrafi adları.
- `data/processed/sources/overture_places_tr.csv`: Overture Places Türkiye filtresinden alınan kayıtlar; ham Parquet dosyası `data/raw/sources/overture/` altında tutulur.
- `data/manifest.json`: kaynak URL’si, indirme zamanı, dosya boyutu, SHA-256, dışa aktarma zamanı ve satır sayısı.
- `data/source_registry.json`: kaynakların kapsam, dönem, dosya ve edinim metaverisi.

Node koordinatları `poi.csv` içinde, way çizgileri ve alan geometrileri sıkıştırılmış GeoJSONL sidecar dosyasında tutulur. Alan geometrileri Pyosmium ile oluşturulur; rota gibi alan oluşturmayan relation türleri geometri sidecar’ına alınmaz. Doğal alanlarda adı bulunan özellikler ile belirlenmiş adsız doğal özellik türleri POI adayıdır. Diğer adsız doğal etiketler gürültüyü sınırlamak için dışarıda bırakılır.

CSV ve geometri sidecar’ı geçici dosyalara yazılır ve tarama başarıyla bittiğinde yayımlanır. Alan geometrisi üretimi PBF’yi ek geçişlerle tarar ve node konumlarını önbelleğe alır; dışa aktarımın önceki sürümden uzun sürmesi beklenir. Geometrisi bozuk tekil nesneler atlanır; sayıları ve örnekleri manifestte tutulur. Yarım kalan dışa aktarma tamamlanmış CSV’nin yerine geçmez.

## Sıradaki adım

Önce `notebooks/02_osm_overture_match_candidates.ipynb` dosyasını çalıştırıp eşleşme adayları ve belirsizlik özetini inceleyin. Bu sonuçlara dayanarak kayıt birleştirme kurallarını netleştirin; otomatik birleştirmeden önce örnek adayları doğrulayın.

## Kaynak bilgisi

Veri kaynağı ve lisans metaverisi manifestte tutulur. Ham/kullanılmış veri üzerinde akademik atıf: © OpenStreetMap contributors — https://www.openstreetmap.org/copyright.
