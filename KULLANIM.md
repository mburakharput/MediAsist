# MediAsist

Windows için dizi/film adlandırma, medya arşivi düzenleme, altyazı ve MKV işlem uygulaması. Lacivert-turkuaz, açık zeminli PySide6 masaüstü arayüzü kullanır.

## Kurulum ve açılış

Windows 64 bit ve Python 3.10 veya üstünün 64 bit sürümü gerekir. Proje klasöründe:

```powershell
python -m pip install -r requirements.txt
```

Ardından **MediAsist.cmd** dosyasına çift tıklayın. Alternatif olarak:

```powershell
python -B uygulama/Baslat.py
```

Word ile yazım denetimi için masaüstü Microsoft Word ve Türkçe yazım sözlüğü; video teknik bilgisi için `ffprobe`; MKV işlemleri için MKVToolNix (`mkvmerge`, `mkvpropedit`) gerekir. Bu araçlar PATH üzerinden bulunmalıdır. Dizi eşleştirme ve yayın yıllarını alma internet bağlantısı kullanır. Diğer yerel editör araçları için API anahtarı gerekmez.

## Python gerektirmeyen Windows sürümü

Taşınabilir pakette **MediAsist.exe** dosyasını açın. Yanındaki `_internal` klasörünü birlikte tutun. Bu biçim Python ve arayüz bileşenlerini içerir; Word, ffprobe ve MKVToolNix gereksinimleri sürer.

Kaynak koddan taşınabilir paket oluşturmak için [paketleme/README.md](paketleme/README.md) yönergelerini kullanın. Derlenen dosyalar Git deposuna eklenmez.

## Çalışma alanları

- **İsimlendirme:** bileşen seçimi ve sırası, canlı hedef önizlemesi, profil kaydı, toplu bilgi düzenleme, aynı adlı diziler için kanal/tarihle seçim. `E01` biçimi sezon belirtilmediğinde `S01E01` olarak okunur. Kodekler `x265.HEVC` / `x264.AVC`, ses kanalı `2CH` / `6CH` şeklinde yazılır. Yayıncı öncesi ayırıcı varsayılan olarak `-`, isteğe bağlı olarak `.` veya bileşen ayırıcısıdır.
- **Arşiv Düzenleyici:** dosya adlarını koruyarak dizi/sezon/S00 klasörlerine taşıma. Mini dizi / tek sezon / belgesel düzeninde `Dizi Adı (Yıl)` klasörü oluşturulur. Yılları otomatik bul, boş alanları TVmaze kaydıyla doldurur. Eklenen kaynak klasörün yanında yeni düzen kurulur; Hedef seç ile ayrı konum belirlenebilir.
- **Altyazı Stüdyosu:** SRT düzenleme, geri al/yinele, hata analizi, kaydırma, iki noktadan senkronizasyon, FPS dönüşümü, bul/değiştir, satır düzenleme ve zamanlanmış metin ekleme. Video önizleme, çalışma kopyasını görüntü üzerinde gösterir; satır zamanına gitme/oynatma ve video zamanını editöre alma sunar. Yazım ve onarım sekmesi V24 Word ve Türkçe inceleme motorlarını kullanır.
- **MKV Merkezi:** parça tarama, dil/altyazı işleme ve mevcut V24 güvenlik kontrolleri.
- **Kurtarma Merkezi:** işlem günlükleri, kalıntı tarama, yedek önizleme ve doğrulanmış kopyayla kurtarma.

Dosya ve klasör birlikte eklenebilir; alt klasör taraması kapatılabilir. İşlemler kutucukla işaretli satırları kullanır. Bilgileri düzenle, yalnız değiştirilen alanları tüm işaretlilere uygular. Başarıyla adlandırılan/taşınan dosyalar ilgili işlem listesinden otomatik kalkar.

Sol alttaki **Kurulum durumu** düğmesi Python, ffprobe, MKVToolNix, Word bağlantısı ve video önizleme bileşenlerinin erişimini gösterir. Word bağlantısını dene, mevcut Türkçe sözlük testini açar. Eksik bileşen için yapılacak işlem tabloda görünür.

## Dosya güvenliği

Adlandırma ve taşıma son hedef önizlemesinden sonra uygulanır; mevcut hedeflerin üzerine yazılmaz. İşlemler günlüklenir, hata halinde tamamlanan taşımalar geri alınmaya çalışılır. SRT kayıtları kaynak dosyayı koruyan yeni sürümler oluşturur. Video önizleme videoya yazmaz. Yıl bilgisi veya dizi kimliği belirsizse otomatik tahmin yapılmaz.

Bu depo kaynak kod içindir. Hazır Python/Qt çalışma zamanı, kullanıcı ayarları, kişisel arşiv, rapor, oturum ve yedekler yüklenmez. Önceki V24 kaynak klasörü ayrı tutulur; çalışan motor bağımlılıkları `uygulama/` içinde yer alır.

## Doğrulama

Windows üzerinde, proje klasöründe:

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
python -m unittest discover -s tests -p 'test_*.py' -v
```

Word bağlantısı ve bazı kurtarma yayınlama adımları otomatik testlerde taklit bağımlılıklarla sınanır; gerçek Word/Windows entegrasyonu ayrıca kontrol edilmelidir. Küçük, çalışma için üretilen medya üzerinde gerçek MKV/ffprobe ve uygulama içi video önizleme doğrulanmıştır; bu doğrulama tüm kullanıcı medyalarının sorunsuz oynayacağını garanti etmez.

Devam edilecek noktalar: [DEVAM.md](DEVAM.md).

## Veri kaynakları

Dizi eşleştirme ve yayın tarihleri [TVmaze API](https://www.tvmaze.com/api) üzerinden alınır. Türkçe sözlük verisinin kaynak ve kapsam notları [Sozluk/KAYNAK.md](uygulama/Sozluk/KAYNAK.md) dosyasındadır.

## Posterli klasör simgeleri
Arşiv Düzenleyici → Poster / klasör simgesi: TMDB anahtarını veya okuma erişim belirtecini girin, Dizi/Film türünü ve adı seçerek arayın. Doğru sonucu seçip posteri önizleyin; simgenin uygulanacağı tam klasör yolunu kontrol ederek onaylayın. Planlanan hedef klasör henüz yoksa bu onayla oluşturulur; videolar taşınmaz. Mevcut bir arşiv için Başka klasör ekle kullanılabilir. Ekleyince TMDB poster aramasını aç seçeneği, klasör/dosya eklerken arama ekranını otomatik açar. Anahtar isteğe bağlı Windows DPAPI ile Ayarlar içinde şifrelenir. Simgeyi geri al, yalnız MediAsist’in değişmemiş kayıtlarından önceki desktop.ini ayarını geri yükler. Mevcut MediAsist simgesini değiştirmek için önce geri alın. Canlı TMDB araması kişisel anahtar girilene kadar doğrulanmış sayılmaz.

Uygulama [TMDB arama](https://developer.themoviedb.org/docs/search-and-query-for-details), [görsel](https://developer.themoviedb.org/docs/image-basics) ve [Windows klasör özelleştirme](https://learn.microsoft.com/en-us/windows/win32/shell/how-to-customize-folders-with-desktop-ini) yöntemlerini kullanır. This product uses the TMDB API but is not endorsed or certified by TMDB.

## Ayarlar ve pencere
Sol alttaki Ayarlar ekranında Açık/Koyu tema, Kompakt/Geniş/Son boyutu hatırla açılış seçenekleri, açılış menüsü, alt klasör tarama, otomatik poster araması, altyazı dil etiketleri ve korumalı TMDB anahtarı bulunur. Tema Kaydet ve uygula ile anında değişir; açılış seçenekleri sonraki çalıştırmada kullanılır. Varsayılan pencere 1180x760; kullanılabilir ekran alanına göre küçülür. Dar genişliklerde profil panelleri alta, araçlar daha az sütuna geçer; içerik gerektiğinde dikey kaydırılır. Pencere normal Windows büyütme düğmesiyle büyütülebilir. Yerel tercihler Ayarlar/uygulama.json dosyasında tutulur ve Git’e eklenmez.
