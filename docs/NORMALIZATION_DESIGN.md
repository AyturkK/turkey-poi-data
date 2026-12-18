# POI Normalization Design

## POI Attribute Transformation Pipeline
Tüm normalizasyon adaptörleri ham kaydı aşağıdaki sırayla işler.

| # | Aşama | Amaç | Örnek | Projedeki yeri (mevcut/planlanan) |
|---|-------|------|-------|-----------------------------------|
| 1 | Direct Schema Mapping | Önceden tanımlı doğrudan alan eşlemeleri | `name → name` | adapters/* |
| 2 | Semantic Schema Mapping | Kaynak alanının hedef şemadaki anlamsal karşılığı | `city → province` | semantic/ |
| 3 | Value Canonicalization | Değerleri kanonik gösterime çevirme | `İSTANBUL → istanbul` | normalizers/values.py |
| 4 | Reference Resolution | Kod/referans/belirsiz ifadeleri çözme | `TR-35 → İzmir` | reference_data/, normalizers/admin.py |

## Kurallar
- Ham veri `raw_record` içinde korunur, dönüşümler onu değiştirmez.
- (sonra eklenecek: aşama sırası esnekliği, hata/belirsizlik durumunda davranış, provenance...)
- Ortak fonksiyonlar saf ve deterministik olur. Bunlar normalizasyon adaptörleri için birer tool niteliğinde olur. Adaptör hangi tool ne zaman çağrılacak/çağrılmayacak kararını verir.
- Ham veriden çıkarılabilecek, bizim sistemimizin dilinde olan (yani uygun format/anlayabileceği) bilgilerin hepsini, 
sisteme doğru şekilde adapte etmek adaptörün sorumluluğundadır. Eğer sistemimizin tanıdığı bir bilgi ham bilgide yoksa, o zaman adaptör None olarak çevirmelidir.

## Açık Sorular / TODO
- Aşamalar BasePOIAdapter'da template method olarak mı zorunlu kılınacak? (muhtemelen evet)