# Proje Hedefi ve Yol Haritası

## Nihai hedef ve mimari aşamalar

Akademik literatürdeki turizm tanımına göre **tüm Türkiye'yi kapsayan ve turizm kapsamıyla sınırlı olan**, doğru, güncel ve kaynakları izlenebilir bir POI veri kümesi oluşturmak; ardından bu veri kümesi üzerinde Türkiye'nin yerel özelliklerini ve veri zenginliğini temsil eden, akademik olarak savunulabilir **hiyerarşik bir turizm taksonomisi üretmek ve POI ataması yapmak**.

Proje aynı depo içinde veri sözleşmesiyle ayrılan iki aşamalı modüler bir yapı izler:
- **Aşama 1 — Veri Kümesi ve Conflation Katmanı (mevcut odak):** Ham kaynak edinimi, normalizasyon, tekilleştirme/birleştirme ve zenginleştirme adımlarıyla kanonik POI ve tamamlayıcı kavramsal veri kümesini üretir.
- **Aşama 2 — Hiyerarşik Taksonomi ve Sınıflandırma Katmanı:** Ham kaynak adaptörlerine bağımlı olmadan yalnızca Aşama 1'in kanonik çıktısını girdi olarak alır; hiyerarşik turizm taksonomisini inşa eder ve POI'leri sınıflandırır.

Mevcut depo adı (`graduation_project_data`), modül isimleri ve ara şemalar donmuş nihai mimari kararlar değildir; gerçek dünya verisinin sorunları ve projenin ihtiyaçları doğrultusunda evrilmeye açıktır.

## Kapsam ve sınırlar

### Kapsam içi

1. **Çekirdek turizm POI'leri (Türkiye geneli):** Akademik turizm çerçevesine göre turistik çekim unsuru olan veya turizm karakteristik hizmeti sunan mekânlar — kültürel, tarihî, arkeolojik ve endüstriyel miras; doğal koruma alanları, mağaralar, dağlar, plajlar ve jeolojik miras; kültür, yürüyüş, bisiklet, dalış, kayak ve deniz turizmi noktaları; turistik anlam taşıyan yeme-içme, konaklama ve deneyim tesisleri.
2. **Turistik veya yöresel-özgün yeme-içme mekânları:** Yeme-içme kategorisinde ya doğrudan turizm tanınırlığı olan (turizm belgeli tesisler, gastronomi rehberi seçkileri, bağ/zeytinyağı tadım noktaları, asırlık/tarihî işletmeler) **ya da** henüz turistik ünü olmasa bile Türkiye'ye/yöreye özgü bir yiyeceği, coğrafi işaretli ürünü veya yerel mutfak geleneğini temsil ettiği için potansiyel kültürel çekim değeri taşıyan işletmeler hedeflenir. Menü, mutfak türü ve yöresel uzmanlık sinyalleri sınıflandırmayı beslediği ölçüde toplanır.
3. **Tamamlayıcı kavramsal ve sınıflandırma katmanı:** POI'leri tanımlayan, birbirinden ayıran ve gruplandıran veriler (kaynakların kendi kategori sistemleri, somut olmayan kültürel miras, coğrafi işaretler, yaratıcı şehirler, kavramsal tanımlar) çekirdek POI kayıtlarından **ayrı veri katmanlarında** tutulur.

### Kapsam dışı ve genel kaynakların rolü

- **Turizm dışı jenerik günlük mekânlar:** Kamu kurumları, hastaneler, okullar ile hem turistik tanınırlığı olmayan hem de Türkiye'ye/yöreye özgü kültürel bir ayırt edicilik taşımayan standart günlük tüketim işletmeleri (jenerik büfe/kantin, standart fast-food ve paket servis mutfakları vb.) nihai veri kümesinin kapsamı dışındadır.
- **Genel taban kaynaklarının (OSM, Overture, GeoNames) rolü:** Bu kaynaklar tüm kayıtları doğrudan veri kümesine aktarmak için değil; küratörlü/resmî kaynaklarla eşleştirmek (entity matching), eksik öznitelikleri tamamlamak (fusion) ve Türkiye'ye özgü mutfak/kültür sinyali taşıyan yerel aday POI'leri seçici biçimde keşfetmek için referans havuzu olarak kullanılır.

## Veri ilkeleri

- Her kaynağın ham gözlemlerini ve kaynak kimliğini koru.
- Ham indirme veya kaynak yanıtı üzerine yazılmadan, benzersiz bir yakalama sürümüyle saklanmalı.
- Her yakalama; kaynak kimliği, özgün URL, edinim zamanı, varsa yayın/snapshot sürümü, dosya özeti ve kayıt sayısıyla tanımlanmalı.
- Kaynakta bulunan ancak ortak şemaya alınmayan alanlar ham kayıtta korunmalı; ortak şema yalnızca kullanım görünümüdür.
- İşlenmiş her çıktı, kaynak yakalama kimliğini ve kullandığı şema/işlem sürümünü taşımalı.
- Kaynakları birleştirirken aynı POI olduğuna dair kanıtı ve eşleşme güvenini sakla.
- Kaynaklar çeliştiğinde bilgiyi sessizce silme; alanın kaynağını, zamanını ve kalite durumunu kaydet.
- Güncel ad veya menü gibi değişebilen bilgileri gözlem tarihiyle tut.
- Sınıflandırmada kullanılacak özellikleri mümkün olduğunda kaynağa bağla. Menüden çıkarılan yemek odağı gibi yorumları doğrudan kaynak verisiymiş gibi gösterme.
- Hatalı, eksik ve belirsiz kayıtları kalite işaretleriyle ayır; kanıtsız biçimde düzeltme veya eleme.

## Source Management sözleşmesi

- Kaynak kataloğu kaynak kimliğini, türünü, yayıncısını, kapsamını, kaynak adreslerini, önceliğini, güvenilirlik değerlendirmesini, lisansını ve güncelleme sıklığını tanımlar.
- Kaynak tanımları ile son edinim özeti ayrı, sürümlü şemalarda tutulur. Ortak API ikisini ve yerel dosya durumunu birleştirerek sunar.
- Katalog, her kaynağın sürümleme yöntemini belirtir. Son edinimin kaynak sürümü, edinim zamanı, dosya özeti, kayıt sayısı ve yolları API’den görülebilir.
- Güvenilirlik seviyesi kanıtla değerlendirilene kadar `not_assessed` kalır; öncelik `detailed`, `baseline` veya `reference` olarak belirlenir.
- Source Management kaynak tanımı ve son durum görünümünü yönetir. Ham yakalama arşivi ve edinim geçmişi Data Acquisition sorumluluğundadır.

## Uygulama yaklaşımı

- Veri toplama, normalizasyon, eşleştirme, kalite kontrolü ve zenginleştirme bağımsız, yeniden kullanılabilir modüller olmalı.
- Notebook, CLI betiği ve web arayüzü işlem mantığını kopyalamak yerine bu modülleri çağırmalı.
- Modüller açık girdi/çıktı sözleşmeleriyle çalışmalı; arayüz veya çalışma ortamına özgü durumu işlem mantığına taşımamalı.
- Notebooklar keşif ve değerlendirme için kullanılmalı; işe yarayan tekrarlanabilir işlemler ortak modüllere alınmalı.

## Sıradaki adım

OSM ve Overture eşleşme adaylarını incele. Adayları otomatik birleştirmeden önce ad, telefon, konum, kategori uyumu ve belirsizlik oranlarını değerlendir; sonuçlara göre kaynak birleştirme kurallarını belirle.
