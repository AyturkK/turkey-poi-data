# Proje Hedefi ve Yol Haritası

## Nihai hedef

Türkiye’deki POI’leri kapsayan, mümkün olduğunca doğru, güncel, işlevli ve kaynakları izlenebilir bir veri kümesi oluşturmak. Veri kümesi hiyerarşik taksonomi geliştirmeyi ve POI’lere uygun kategori atamayı desteklemeli.

Projenin temel çıktısı bu veri kümesidir. Taksonomi üretme veya sınıflandırma sistemini geliştirmek, veri kümesini oluşturmaya katkı sağlamıyorsa başlı başına hedef değildir.

## Kapsam ve öncelikler

Veri kümesi Türkiye'ye özgü özellik taşıyanları, işletmeleri, turist çekebilecek yerleri, doğal alanları, ulaşım noktalarını ve diğer anlamlı POI gruplarını kapsar. Mevcut kaynaklardaki düşük öncelikli kayıtlar, temel veri olarak işe yarıyorsa korunur; kapsamlı web araştırması ve ayrıntılı zenginleştirme önceliklere göre yapılır.

### Ayrıntılı veri toplanacak gruplar

1. **Türkiye’nin yerel özelliklerini yansıtan POI’ler:** yöresel yemek ve ürünler, geleneksel pazarlar ve zanaatlar, yerel tarih ve kültürle ilişkili mekânlar. Yerellik tek bir kategori değildir; farklı POI kategorilerinde kanıtla desteklenen bir nitelik olarak değerlendirilir.
2. **Yiyecek işletmeleri:** restoranlar başta olmak üzere kafe ve diğer yeme içme yerleri. Menü öğeleri, yemek odağı, mutfak türü, güncel ad ve işletme bağlantıları sınıflandırmaya katkı sağladığı ölçüde toplanır. Menüden çorba, balık veya burger ağırlığı gibi anlamlı uzmanlık sinyalleri çıkarılır.
3. **Turist çekebilecek yerler:** kültürel, tarihî, turistik ve rekreasyon amaçlı POI’ler.

### Temel kapsamda korunacak gruplar

Doğal alanlar, ulaşım noktaları, kamu ve sağlık kurumları, hizmet ve diğer POI’ler; mevcut kaynakların sağladığı ad, konum, kategori ve ayırt edici özelliklerle kapsanır. Her gruba aynı ayrıntı veya araştırma maliyeti uygulanması gerekmez.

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
