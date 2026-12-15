# Türkiye Turizm POI Veri Seti ve Hiyerarşik Taksonomi Sistemi

Projenin nihai amacı; akademik literatürdeki turizm tanımına göre **tüm Türkiye'yi kapsayan ve turizm kapsamıyla sınırlı olan**, kaynağı ve güncelliği izlenebilir bir POI veri seti oluşturmak ve bu veri seti üzerinde Türkiye'nin yerel özelliklerini temsil eden, akademik olarak savunulabilir **hiyerarşik bir turizm taksonomisi üretip POI ataması yapmaktır**.

Sistem aynı depo içinde veri sözleşmesiyle ayrılan iki modüler aşamadan oluşur:
1. **Aşama 1 — Veri Seti ve Conflation Katmanı:** Kaynak edinimi, normalizasyon, tekilleştirme/fusion ve zenginleştirme ile kanonik POI ve tamamlayıcı kavramsal veri setini üretir.
2. **Aşama 2 — Hiyerarşik Taksonomi ve Sınıflandırma Katmanı:** Aşama 1'in ürettiği kanonik veri setini girdi olarak alır; Türkiye'ye özgü hiyerarşik turizm taksonomisini inşa eder ve POI'leri sınıflandırır.

*(Not: Mevcut depo/modül adları ve mimari yapı donmuş kararlar değildir; gerçek dünya verisinin ve projenin ihtiyaçlarına göre evrilmeye açıktır.)*

## Veri Kapsamı

- **Çekirdek POI katmanı:** Kültürel ve tarihî miras, doğal alanlar, rota ve aktivite noktaları ile doğrudan turistik anlam taşıyan veya Türkiye'ye/yöreye özgü kültürel-gastronomik özgünlük (potansiyel çekim değeri) barındıran yeme-içme, konaklama ve deneyim mekânları.
- **Tamamlayıcı kavramsal katman:** POI'leri tanımlayan, ayıran ve gruplandıran kavramsal tanımlar, kaynakların kendi sınıflandırmaları ve bölgesel/tematik gruplar (çekirdek POI kayıtlarından ayrı katmanda tutulur).
- **Kapsam dışı:** Hem turistik tanınırlığı olmayan hem de yerel-kültürel özgünlük taşımayan standart günlük işletme ve kurumlar (hastaneler, kamu daireleri, jenerik büfe/zincir/paket servis mutfakları vb.) nihai veri setine dahil edilmez. OSM ve Overture gibi genel kaynaklar ham döküm için değil; eşleştirme, öznitelik tamamlama ve yerel özgünlük sinyali taşıyan aday POI'leri seçici olarak yakalamak için referans havuzu olarak kullanılır.

## İşleyiş
Low, Tekler & Cheah (2021) – An End-to-End Point of Interest (POI) Conflation Framework çalışmasından esinlenilmiştir. Bu çalışmanın önerdiği pipeline yaklaşık olarak:

### 1) Data Acquisition 
Farklı kaynaklardan ham POI verilerinin toplanması. Kaynak ve edinim geçmişinin korunması.

### 2) Schema Standardisation
Farklı kaynakların farklı veri yapılarını ortak bir veri modeline dönüştürmek.

### 3) Data Value Normalization
İsim, adres, telefon, koordinat gibi çeşitli alanların tutarlı biçime getirilmesi.

### 4) Data Quality Assignment
Eksik, hatalı ve tutarsız verilerin tespit edilmesi.

### 5) Taxonomy Mapping
Farklı kaynak kategorilerinin ortak sisteme eşlenmesi.

### 6) Entity Resolution (POI Matching)
Aynı gerçek dünya varlığına ait farklı kayıtların belirlenmesi.

### 7) Entity Fusion (POI Unification)
Eşleşen kayıtların birleştirilerek tek bir kanonik POI oluşturulması.

### 8) Data Verification
Birleştirilmiş kayıtların doğruluk ve bütünlük açısından kontrolü.

Bu sistemde:

### poi_sources
Kaynak tanımları, yapılandırmaları, edinim geçmişi ve kaynak adaptörlerinin merkezi olarak kaydedilmesi ve yönetilmesi

### poi_acquisition
Ham verilerin edinilmesi. poi_sources modülünde tanımlanan kaynak adaptörleri kullanılır.

### poi_normalization
Ortak veri modeline dönüştürme ve alan normalizasyonu

### poi_quality
Henüz birleştirilmemiş (fusion edilmemiş) kayıtların kalite durumunun belirlenmesi. (Burada işlem sıralamasından ziyade, girdi türünü belirtir. Yani henüz birleştirilmemiş girdi.)
Örneğin: koordinat geçerli mi, adres alanları tutarlı mı vs.

### poi_taxonomy
Conflation hattı içinde kaynak kategorilerini korumak ve eşleştirme/birleştirme için gereken temel kategori eşleştirmelerini yapmak.
Kapsamlı, Türkiye'ye özgü nihai hiyerarşik taksonomi üretimi ve POI sınıflandırma işi bu modülde değil, kanonik veri setini tüketen **Aşama 2** katmanında yapılır.

### poi_matching
Aynı gerçek dünya varlığına ait farklı kayıtların belirlenmesi

### poi_fusion
Eşleşen kayıtların akıllıca birleştirilerek tek bir kanonik POI oluşturulması.
Örneğin, basit bir birleştirme işleminden ziyade, osm restoranın telefonunu daha doğru söylemiş, overture ise adresini daha doğru söylemiş olabilir. Fusion bu tarz çözümlemeleri yapabilmeli, birleştirme kararlarının gerekçeleri ve kaynakları da korunmalı.

### poi_verification
Birleştirilmiş kayıtların (fusion sonrası) doğruluk ve bütünlük açısından kontrolü. (Burada işlem sıralamasından ziyade, girdi türünü belirtir. Yani birleştirilmiş girdi.)
Örneğin: Birleştirme sonucunda yanlış kayıtlar bir araya getirilmiş mi, değerli bilgiler kaybolmuş mu vs.

### poi_enrichment
Ekstra veri toplama ve araştırma. 
Örneğin:
- Bir restoranın menüsünü, mutfak türünü ve yöresel yemeklerini daha detaylı araştırma, inceleme ve sisteme adapte etme.
- Tarihi yerler için tarihçe, kültürel önem
- Turistik yerler için ziyaret bilgileri ve özellikler
- Yerel işletmeler için geleneksel ürünler ve hizmetler

### poi_dashboard
Debugging ve sistemi anlama gibi amaçlar için, yukarıdaki modüllere ayrıntılı bakış sağlayan bir arayüz. (Yukarıdaki modüllerin tüketicisi konumundadır.)


#### Notlar
poi_normalization ile poi_taxonomy arasındaki sınır

Normalization, kaynak kategorilerini ortak veri modelinde korumalı. Taxonomy ise bunları gerektiğinde temel kategorilere eşlemeli.

Örneğin:
- Normalization: amenity=restaurant bilgisini kaydeder.
- Taxonomy: Bu kaydı temel restaurant kategorisiyle ilişkilendirir.

## Kurulum

VS Code çalışma alanı `.venv` ortamını kullanacak şekilde yapılandırılmıştır. Proje kod paketi editable modda kurulur; böylece notebook ve betikler çalışma dizininden bağımsız olarak `poi_dashboard` modüllerini bulur. Paketleri yalnızca bu ortama kurun:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```
