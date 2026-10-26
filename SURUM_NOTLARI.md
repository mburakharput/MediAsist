# 10.27.1 (iç sürüm 2026.10.27.1)

- İmzalı küçük Python yamaları için güvenli başlangıç altyapısı eklendi. Bu ilk geçiş tam kurulum paketiyle yapılır.
- Yama uygulama içinden doğrulanır; kapanış kabul edilmeden etkinleştirilmez. Açılış onaylanmazsa önceki doğrulanmış yamaya veya temel kuruluma dönülür.
- Güncelleme altyapısı, yerel araçlar ve bağımlılıklar için tam kurulum kullanılmaya devam eder.
- 327 otomatik test ve geçici Windows kurulumunda dokuz yama kabul kontrolü geçti.

# 10.26.1

- Eşleştirme yönü seçilebilir: altyazı videonun adını veya video altyazının adını alır. Ters yönde de altyazı video klasörüne taşınır; dil etiketleri video adına eklenmez.

- Video–altyazı eşleştirmesi altyazıları videonun klasörüne, videonun adıyla taşır.
- Altyazı ekle düğmesi ZIP / RAR arşivlerini güvenle açar; arşiv asılları korunur.
- Hedefin tam yolu önizlemede gösterilir; dil etiketleri ve üzerine yazmama koruması sürer.

## 10.25.3 (iç sürüm 2026.10.25.3)

- Tekrarlanan üst Güncellemeler menüsü kaldırıldı. Güncelleme kontrolü ve yükleme soldaki tek düğmeden yapılır.
- Sol alttaki gereksiz açıklama kaldırıldı; kısa sürüm numarası tek yerde gösterilir.
- Sol menü boşlukları ve güncelleme mesajları sadeleştirildi.

## 10.25.2 (iç sürüm 2026.10.25.2)

- Güncellemeler sol menüde Ayarlar’ın üstüne taşındı; kısa sürüm sol altta gösterilir.
- Dosya seçiciler dışında formlar ve onaylar ana çalışma alanında açılır; bildirimler uygulama içinde gösterilir.
- Klasör düzeni anlaşılır hazır seçenekler ve canlı örnek ağaçla düzenlenir; gelişmiş şablonlar korunur.
- Bileşenler taranır; hazırsa indirme yapılmaz, eksikse imzalı kurulum paketiyle mevcut kurulum onarılır. Word isteğe bağlıdır.
- Kurulum Türkçe / İngilizce seçilebilir; bitiş ekranında isteğe bağlı masaüstü kısayolu oluşturulabilir.

## 10.25.1 (iç sürüm 2026.10.25.1)

- Görünen sürümden yıl kaldırıldı. Windows listesinde MediAsist 10.25.1 gösterilir; version ifadesi kullanılmaz. İç güncelleme kimliği ve sıralaması korunur.

- Analiz ve eksik yayıncı / kaynak tercihleri tek pencerede birleştirildi. MKV ve arşiv ekranlarında dosya / klasör / ZIP / RAR seçimi tek düğmeden yapılır.
- Sezon yılları kendi sezon ve bölüm tarihlerinden bulunur; otomatik yıl bulma yanlış sezon yıllarını düzeltir. Tarih bulunamazsa dizi genelinin yıl aralığı kullanılmaz.
- Dizi, film ve bölüm adlarındaki Windows dosya adına uygun olmayan karakterler hedef adlarda temizlenir; özgün arama bilgisi korunur.

# MediaSist 2026.10.24.4

Windows için bağımsız taşınabilir paket.

- Arşiv Düzenleyici'de dizi ve sezon klasörleri artık ayrı ayrı işaretlenebilir; yalnızca seçilen klasör katmanları oluşturulur.
- Seçimler klasör profiline kaydedilir; ZIP/RAR içe aktarılan dosyalarda da geçerlidir.
- Dosyalar yeniden adlandırılmaz; özgün dosya adları korunarak taşınır.
- 212 otomatik test geçti.

## Önceki sürüm: 2026.10.22.13

Windows 64 bit için kurulum gerektirmeyen taşınabilir paket.

- Python, FFmpeg/FFprobe, MKVToolNix araçları ve RAR açıcı pakete dahildir.
- Boşluk ve Türkçe karakter içeren klasörlerde arayüz teması ve SVG simgeleri düzeltildi.
- MKV ses/altyazı seçimi, aynı adlı Türkçe altyazıyı varsayılan olarak gömme ve ses izlerini dile göre adlandırma.
- Sayfa içinde Türkçe işlem onayı ve MKV listesini temizleme.
- ZIP/RAR içeriğini uygulama bölümlerine ekleme.
- Word gerektirmeyen yerel Türkçe denetim; Word ile ek denetim isteğe bağlıdır.
- Toplu otomatik altyazı senkronunda güven kontrolleri; yeni SRT çıktısı oluşturulur.

## Kullanım

ZIP'i tamamen çıkarıp MediAsist.exe dosyasını açın. _internal klasörü EXE'nin yanında kalmalıdır. Çevrimiçi yapım aramaları internet gerektirir. Kullanıcı ayarları ve medya dosyaları pakete dahil değildir.

## Doğrulama

166 testten oluşan temel test takımı geçti. Tema düzeltmesinden sonra 7 arayüz testi ve açık/koyu tema için boşluklu Türkçe dosya yolu testi geçti. Son EXE ve ZIP'ten farklı klasöre çıkarılan kopya, sistem medya araçları ve Word çağrıları engellenerek doğrulandı. Gerçek deneme medyası üzerinde MKV gömme/çıkarma, ses iz adı, RAR açma ve yerel yazım denetimi kontrol edildi.

Araç sürümleri, lisansları ve kaynak bağlantıları paketin _internal/araclar/KAYNAKLAR.txt dosyasındadır.
