# AGENTS.md

## Türkiye POI Veri Seti Oluşturma Sistemi

Bu projenin çıktısı; Türkiye'nin yerel özelliklerini yansıtan hiyerarşik bir taksonomi ağacı oluşturan ve taksonomiye poi ataması yapan bir sistem'in girdisi olacaktır. Yani bu sistem, Türkiye'deki turizm POI'lerinden oluşan bir veri seti oluşturacaktır.

Bu veri seti özellikle turizm POI'lerine odaklanmaktadır. Turizm kavramı ise akademik temellere dayandırılmalıdır.

## Veri Toplama Genel Kuralı

Yalnızca POI kayıtları toplanmaz; POI'leri tanımlayan, birbirinden ayıran, gruplandıran ve aralarındaki ilişkileri açıklayan veriler (kavramsal tanımlar, kaynakların kendi sınıflandırmaları, tematik gruplar vb.) de abartıya kaçmadan toplanır. Ancak çekirdek POI verisi ile bu tamamlayıcı veriler birbirinden ayrı veri katmanlarında tutulur.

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
Kaynak kategorilerini korumak.
Basit ve gerekli kategori eşleştirmelerini yapmak.
İhtiyaç duyulursa temel kategoriler atamak.
Kapsamlı, Türkiye'ye özgü hiyerarşik taksonomi oluşturma ve sınıflandırma işini ayrı sisteme bırakmak. (Çünkü bu sorumluluk zaten bu sistemin çıktısını kullanacak, en başta bahsettiğimiz sisteme ait.)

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