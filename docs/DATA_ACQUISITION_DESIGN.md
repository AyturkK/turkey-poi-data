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
  connectors/     # Kaynak başına edinim adaptörleri
```

Notebook, CLI ve web arayüzü `poi_acquisition.service` API’sini çağırır. Kaynağa özel ağ ve biçim işlemleri connector içinde kalır.

## Uygulama sırası

1. Yakalama modeli, sürümlü saklama ve manifest API’si.
2. Mevcut GeoNames ve belediye CSV indirmelerini connector’lara ayırma.
3. OSM PBF ve Overture connector’larını taşıma; bunları kullanıcı başlatmalı ve ilerleme raporlu tutma.
4. Dashboard ve CLI’ı ortak edinim servisine bağlama.

İlk aşama yalnızca edinim ve ham dosya izlenebilirliğini kapsar. Ortak şemaya dönüştürme ayrı Data Normalization aşamasıdır.
