# AGENTS.md

## Türkiye Turizm POI Veri Seti ve Hiyerarşik Taksonomi Sistemi

### Nihai Amaç ve İki Aşamalı Yapı
Projenin nihai amacı; akademik literatürdeki turizm tanımına göre **tüm Türkiye'yi kapsayan ve turizm kapsamıyla sınırlı olan** bir POI veri seti üzerinde, Türkiye'nin yerel özelliklerini ve veri zenginliğini iyi temsil eden, akademik olarak savunulabilir **hiyerarşik bir turizm taksonomisi oluşturmak ve POI ataması yapmaktır**.

Bu depo tek çatı altında birbirinden veri sözleşmesiyle ayrılan iki modüler aşamadan oluşur:
- **Aşama 1 — Veri Seti ve Conflation Katmanı (mevcut odak):** Farklı kaynaklardan Türkiye geneli turizm POI'lerini ve tamamlayıcı kavramsal verileri toplar, normalize eder, eşleştirir ve birleştirerek kanonik veri setini üretir.
- **Aşama 2 — Hiyerarşik Taksonomi ve Sınıflandırma Katmanı:** Ham kaynak adaptörlerine doğrudan bağımlı olmadan yalnızca Aşama 1'in ürettiği kanonik POI + kavram çıktısını tüketir; nihai Türkiye turizm taksonomisini üretir ve POI atamasını yapar.

> **Mimari ve isimlendirme notu:** Depo adı (`graduation_project_data`), paket adı ve mevcut modül yapısı projenin erken döneminden kalmadır; projenin yalnızca veri toplamayla sınırlı olduğu anlamına gelmez. Mevcut yapı kesinleşmiş katı mimari kararlar değil, gerçek dünya verisinin sorunları ve projenin ihtiyaçları doğrultusunda evrilmeye açık mühendislik kararlarıdır.

### Veri Kapsamı: Ne Topluyoruz, Ne Toplamıyoruz?
- **Kapsam İçi (Çekirdek POI Katmanı):** Akademik turizm literatürüne göre doğrudan turistik çekim unsuru / turizm karakteristik hizmeti olan **veya** henüz turistik ünü olmasa bile Türkiye'ye/yöreye özgü kültürel, tarihsel ya da gastronomik özgünlük taşıdığı için potansiyel çekim değeri barındıran Türkiye geneli POI'ler (kültürel ve tarihî miras, doğal alanlar, rota ve aktivite noktaları, turistik veya yöresel-özgün yeme-içme, konaklama ve deneyim mekânları).
- **Kapsam İçi (Tamamlayıcı Kavramsal Katman):** Yalnızca POI kayıtları toplanmaz; POI'leri tanımlayan, birbirinden ayıran, gruplandıran ve aralarındaki ilişkileri açıklayan veriler (kavramsal tanımlar, kaynakların kendi sınıflandırmaları, coğrafi işaretler, tematik/bölgesel gruplar vb.) de abartıya kaçmadan toplanır. Çekirdek POI verisi ile bu tamamlayıcı veriler **ayrı veri katmanlarında** tutulur.
- **Kapsam Dışı (Turizm Dışı Jenerik Mekânlar):** Hem doğrudan turistik tanınırlığı olmayan hem de Türkiye'ye/yöreye özgü kültürel bir ayırt edicilik taşımayan standart günlük/rutin mekânlar (kamu daireleri, hastaneler, okullar, standart zincir/büfe/kantin ve paket servis mutfakları vb.) nihai veri setinin hedefi değildir. **OSM ve Overture** gibi genel kaynaklar tüm kayıtları doğrudan veri setine dökmek için değil; küratörlü kaynaklarla eşleştirme/zenginleştirme yapmak ve yerel-kültürel özgünlük sinyali taşıyan aday POI'leri seçici biçimde keşfetmek için referans havuzu olarak kullanılır.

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

## Tech Stack
.venv kullanılacaktır. Arayüz için şu anda streamlit var. Ancak ileride değiştirilebilir.

## Coding Standards
Öncelikler:
- Modüler yapı. Mümkün olduğunca bağımsız modüller olmalı. Ancak gereğinden fazla da abstraction yapılmamalı.
- Kolay anlaşılabilir ve okunabilir kod çok önemli. Modern best practices kullanılmalı.
- Naming conventions: Modern best practices takip edilmeli.
- Her geliştirme adımının sonunda çalıştırılıp incelenebilecek bir şeyler elde edilmeli. Yani sistem modüler ve adım adım geliştirilmeli.
- Loose coupling, high cohesion. Modüller arası bağımlılık minimum olmalı. Modüller kendi başına çalışabilmeli.
- Git commitleri, gerektiği zaman önerilmeli ve conventional commits mesaj conventionına göre uygun mesaj önerilmeli. (https://www.conventionalcommits.org/en/v1.0.0/)


## Workflow
- Geliştiriciyle beraber ilerlenmeli. Geliştiricinin atılan adımları anlaması sağlanmalı.
- Mimari kararları zamanla değişip şekillenebilir. Projenin ihtiyaçlarına göre hareket edilmelidir.
- İnce detaylarda kaybolmaktansa; çalışan, geliştirilebilir ve anlaşılabilir bir sistemin ortaya çıkması öncelikli olmalıdır.
Ek özellikler ileride de eklenebilmelidir.
- Akademik literatürdeki yaklaşım ve kabullere saygı duyulmalıdır. Ancak sistemin ihtiyaçları ve gerçek dünya verisi göz önünde bulundurularak, gerektiğinde bu kabuller esnetilebilir.