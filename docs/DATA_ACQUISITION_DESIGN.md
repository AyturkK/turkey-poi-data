# Data Acquisition Tasarımı

## Amaç ve sınır

Data Acquisition, kaynaklara özgü connector’larla ham veriyi edinir ve her edinimi izlenebilir bir yakalama olarak kaydeder. Kaynak tanımlarını Source Management’den alır; indirme sonrası dönüştürme ve POI eşleştirme yapmaz.

## Sözleşme

- Ortak servis `source_id` ve isteğe bağlı kaynak sürümü alır; uygun connector’ı `connector_id` ile seçer.
- Connector ham yanıtı değiştirmeden geçici dosyaya yazar ve gerçek URL, kaynak sürümü, edinim zamanı, boyut ve SHA-256 bilgilerini döndürür.
- Ham dosyalar `data/raw/sources/<source_id>/` altında kaynak sürümü veya checksum ile adlandırılmış değişmez dosyalar olarak saklanır.
- Her edinim olayı için `data/acquisitions/<source_id>/<capture_id>.json` manifesti yazılır. Yakalama kimliği olay zamanını ve benzersiz bir eki içerir; manifest kaynak kimliği, connector, istenen ve çözümlenen URL, varsa yayın sürümü, edinim zamanı, ham dosya yolu, boyutu, SHA-256, kayıt sayısı ve durumu kaydeder.
- Aynı kaynak sürümü ve checksum yeniden edinilirse ham dosyanın kopyası oluşturulmaz; yeni edinim manifesti mevcut dosyaya referans verir. Önceki dosyalar ve edinim kayıtları üzerine yazılmaz.
- Başarılı veya başarısız sonuçtan sonra Source Management’in son durum özeti güncellenir. Yakalama geçmişinin asıl kaydı Acquisition manifestleridir.
- Büyük indirmeler, API kota kullanımı ve uzun süren işler açık kullanıcı eylemiyle başlatılır; ilerleme ve hata durumu raporlanır.

Temel API `acquire_source(source_id, version=None)` ve `list_captures(source_id=None)` olur. İlk fonksiyon bir `CaptureResult` döndürür; ikincisi edinim manifestlerini listeler.

## Modül yapısı

```text
poi_acquisition/
  models.py       # İstek ve yakalama sonucu
  service.py      # Connector seçimi ve ortak edinim akışı
  storage.py      # Yakalama dosyası ve manifest yönetimi
  metadata.py     # Kaynak ve kayıt bazlı güncellik / provenance sidecar sözleşmesi
  connectors/     # Büyük taban kaynaklar için edinim adaptörleri (OSM, Overture, GeoNames vb.)
  sources/        # Kurumsal ve tematik turizm kaynak paketleri (fetch.py + çevrimdışı prepare.py)
```

Notebook, CLI ve web arayüzü büyük taban kaynaklar için `poi_acquisition.service` API’sini çağırır.

### Kurumsal ve tematik kaynak paketleri (`poi_acquisition/sources/<source_id>/`)

Resmî envanterler, kültür/doğa rotaları ve tematik turizm kaynakları her kaynak için bağımsız bir paket olarak düzenlenir:

- `fetch.py`: Ham sayfaları, API yanıtlarını veya belgeleri `data/sources/<source_id>/generated/downloads/` altına indirir ve edinim zamanını (`retrieved_at`) `*.meta.json` sidecar dosyasına yazar.
- `prepare.py`: Ağ erişimi yapmadan yalnızca indirilen ham dosyalardan çalışır; kaynaktan çıkarılabilen yapılandırılmış ara çıktıları `data/sources/<source_id>/generated/processed/` altına üretir. Çekirdek POI kayıtları ile kavramsal/sınıflandırma kayıtları (`concepts_and_groups.jsonl` vb.) ayrı dosyalarda tutulur.
- `poi_acquisition/metadata.py`: Veri seti düzeyi güncelleme tarihi (`dataset_updated_at`), kayıt düzeyi güncelleme tarihi (`record_updated_at`) ve bizim çekim tarihimiz (`retrieved_at`) birbirine karıştırılmadan `*.meta.json` sidecar dosyasında saklanır. Hassas kişisel veriler (ör. eşleştirmede kullanılabilecek kişi adları) ana çıktıya sızdırılmaz; `*.sensitive.*` yan dosyasında ayrılır.

## Uygulama sırası

1. Yakalama modeli, sürümlü saklama ve manifest API’si.
2. Mevcut GeoNames ve belediye CSV indirmelerini connector’lara ayırma.
3. OSM PBF ve Overture connector’larını taşıma; bunları kullanıcı başlatmalı ve ilerleme raporlu tutma.
4. Dashboard ve CLI’ı ortak edinim servisine bağlama.

İlk aşama yalnızca edinim ve ham dosya izlenebilirliğini kapsar. Ortak şemaya dönüştürme ayrı Data Normalization aşamasıdır.
