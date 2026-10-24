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

Taşınabilir sürüm medya araçlarını yanında taşır; Python, FFmpeg, MKVToolNix veya 7-Zip kurulması gerekmez. Dahili Türkçe denetim Word olmadan çalışır. Word ile ek denetim için masaüstü Word ve Türkçe sözlük isteğe bağlıdır. Dizi eşleştirme ve yayın yıllarını alma internet bağlantısı kullanır. Diğer yerel editör araçları için API anahtarı gerekmez.

## Python gerektirmeyen Windows sürümü

Taşınabilir pakette **MediAsist.exe** dosyasını açın. Yanındaki `_internal` klasörünü birlikte tutun. Bu paket Python, arayüz ve medya araçlarını içerir; ek kurulum gerektirmez. Word denetimi isteğe bağlıdır.

Kaynak koddan taşınabilir paket oluşturmak için [paketleme/README.md](paketleme/README.md) yönergelerini kullanın. Derlenen dosyalar Git deposuna eklenmez.

## Çalışma alanları

- **İsimlendirme:** bileşen seçimi ve sırası, canlı hedef önizlemesi, profil kaydı, toplu bilgi düzenleme, aynı adlı diziler için kanal/tarihle seçim. `E01` biçimi sezon belirtilmediğinde `S01E01` olarak okunur. Kodekler `x265.HEVC` / `x264.AVC`, ses kanalı `2CH` / `6CH` şeklinde yazılır. Yayıncı öncesi ayırıcı varsayılan olarak `-`, isteğe bağlı olarak `.` veya bileşen ayırıcısıdır.
- **Arşiv Düzenleyici:** dosya adlarını koruyarak dizi/sezon/S00 klasörlerine taşıma. Mini dizi / tek sezon / belgesel düzeninde `Dizi Adı (Yıl)` klasörü oluşturulur. Yılları otomatik bul, boş alanları TVmaze kaydıyla doldurur. Eklenen kaynak klasörün yanında yeni düzen kurulur; Hedef seç ile ayrı konum belirlenebilir.
- **Altyazı Stüdyosu:** SRT düzenleme, geri al/yinele, hata analizi, kaydırma, iki noktadan senkronizasyon, FPS dönüşümü, bul/değiştir, satır düzenleme ve zamanlanmış metin ekleme. Video önizleme, çalışma kopyasını görüntü üzerinde gösterir; satır zamanına gitme/oynatma ve video zamanını editöre alma sunar. Yazım ve onarım sekmesi V24 Word ve Türkçe inceleme motorlarını kullanır.
- **MKV Merkezi:** parça tarama, dil/altyazı işleme ve mevcut V24 güvenlik kontrolleri.
- **Kurtarma Merkezi:** işlem günlükleri, kalıntı tarama, yedek önizleme ve doğrulanmış kopyayla kurtarma.

Dosya ve klasör birlikte eklenebilir; alt klasör taraması kapatılabilir. İşlemler kutucukla işaretli satırları kullanır. Bilgileri düzenle, yalnız değiştirilen alanları tüm işaretlilere uygular. Başarıyla adlandırılan/taşınan dosyalar ilgili işlem listesinden otomatik kalkar.

Sol alttaki **Bileşenler** düğmesi Python, ffprobe, MKVToolNix, Word bağlantısı ve video önizleme bileşenlerinin erişimini gösterir. Word bağlantısını dene, mevcut Türkçe sözlük testini açar. Eksik bileşen için yapılacak işlem tabloda görünür.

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


## 22 Ekim 2026: ZIP ve ortak sürükle-bırak

Dosya seçicisinden veya sürükleyerek tek/çoklu dosya, klasör ve ZIP eklenebilir. Aktif çalışma alanı dosyaları yönlendirir:

- **İsimlendirme ve Arşiv Düzenleyici:** ZIP içindeki bölümler dizi adı/yılıyla eşleştirilir, bölüm adları alınır ve seçili adlandırma profiline göre hedef önizlemesi hazırlanır. Normal dosyaları Arşiv Düzenleyici'ye bırakmak da otomatik tanımayı başlatır.
- **Mini dizi / bitmiş tek sezon:** `Dizi Adı (Yıl)/Dizi.Adı.S01E01.Bölüm.Adı...mkv`. Devam eden veya çok sezonlu yapımda seçili arşiv klasör profili kullanılır. Animasyon/belgesel türü ayrıca gösterilir; sezon yapısı klasör düzenini belirler. Bir sezon bulunması tek başına devam eden diziyi mini dizi yapmaz.
- **Altyazı Stüdyosu:** klasör/ZIP içindeki altyazılar üstteki dosya listesinde görünür. SRT doğrudan düzenlenir; ASS/SSA/VTT/SUB/IDX listelenir ve eşleştirme sekmesinde kullanılabilir. Word kendiliğinden açılmaz.
- **MKV Merkezi:** tek video, klasör ve ZIP içindeki videolar listelenir; araç kurulu değilse dosyalar kaybolmaz, gereksinim satırda görünür.

Kimlik belirsizse doğru dizi seçilir; bölüm/yıl alınamazsa ilgili satır açık uyarıyla bekler. Birden fazla aynı adlı yapım arasında sessiz seçim yapılmaz. ZIP asılları değişmez. İçerik `IceriAktarilanlar/` altında özel çalışma klasörüne açılır. Bu klasörde henüz taşınmamış/düzenlenmiş dosyalar bulunabileceğinden otomatik silinmez. İç içe ZIP ve şifreli ZIP desteklenmez; ZIP içindeki klasörler desteklenir. Güvensiz yollar, bağlantılar, aynı Windows hedef adları, olağandışı sıkıştırma oranı ve disk yetersizliği kontrol edilir.

Hedef seçilmemişse ZIP'in bulunduğu klasörün yanında düzen kurulur. **Hedef seç** ile başka konum belirlenebilir. Son dosya adlarını ve klasör ağacını kontrol edip **Taşıma önizlemesi / onay** ile uygulayın. ZIP'i eklemek tek başına arşivde taşıma yapmaz.

## Güvenlik ve geri alma

MKV temizleme ve iç başlık değişiklikleri orijinal yedeği otomatik silmez. Çıktı atomik olarak ve mevcut hedefin üzerine yazmadan yayımlanır; kaynak değişimi kontrol edilir. Büyük taşıma arka planda yürür; iptal güvenli dosya sınırında tamamlanır. Kurtarma kopya/hash sınırlarında iptal edilebilir; çalışan dış araç çağrısının bitmesi beklenebilir.

Kurtarma Merkezi'nde **Taşımayı / adlandırmayı geri al** güncel JSONL günlüğünü açar. Dosyaların SHA-256 özeti ve konumu doğrulandıktan sonra ters plan gösterilir. Eski, özet içermeyen günlüklerden otomatik geri alma yapılmaz. MKV yedekleri Kurtarma Merkezi'nde incelenir; mevcut hedefin üzerine geri yükleme yapılmaz.

SRT okuyucuları UTF-8, BOM UTF-16 ve Türkçe cp1254 kullanır. Onarımda boşalan imza/reklam blokları çıktıda kaldırılır. Dosya kaydı hatasında nihai adla yarım çıktı bırakılmaz. Tablo üzerinde sağ tıklayarak filtreleme, tüm satırları gösterme ve görünen satırları CSV dışa aktarma kullanılabilir. Ayarlarda anahtar alanını boşaltıp kaydetmek saklanan anahtarı siler.


### ZIP hangi ekrana eklenirse orada açılır

Arşiv Düzenleyici ve İsimlendirme ekranlarında **Dosya / ZIP ekle** ile tek/çoklu ZIP seçilebilir veya ZIP/klasör sürüklenebilir. İsimlendirme, ZIP içindeki videoları kendi listesinde tutar ve seçili adlandırma profiliyle önizler; başka ekrana geçmez. Onaylandığında dosyalar ZIP’in yanında ZIP adıyla açılan klasöre (ZIP içindeki alt klasörleri koruyarak) yazılır. Arşiv Düzenleyici ise dizi kimliğine göre arşiv klasör planını hazırlar. İki akış da ZIP aslını korur.


### RAR desteği

Tek bölümün `.rar` dosyasını veya birden fazla bölüm RAR'ını birlikte sürükleyebilir ya da **Dosya / ZIP / RAR ekle** ile seçebilirsiniz. Arşiv Düzenleyici, İsimlendirme, Altyazı Stüdyosu ve MKV Merkezi aynı güvenli içe aktarma akışını kullanır. Klasör içindeki RAR'lar da bulunur; arşiv asılları değiştirilmez. İsimlendirme kendi ekranında kalır, Arşiv Düzenleyici diziye göre klasör planını üretir.

Parçalı RAR'da tüm parçalar aynı klasörde bulunmalıdır. `.part02.rar` veya `.r00` eklenirse ilk parça aranır; aynı arşivin parçaları ayrı bölümler gibi listelenmez. Eksik/bozuk parça ve şifreli arşiv açıklanır. Şifreli ve iç içe arşivler otomatik açılmaz.

RAR açıcı pakete dahildir. WinRAR veya 7-Zip kurmanız gerekmez. **Bileşenler** ekranında paket içindeki araçları kontrol edebilirsiniz.


### Eksik bölüm bağlantıları

Arşiv Düzenleyici → Arşivi kontrol et → Eksik bölümlere bağlantı ara yolunu kullanın. Doğrulanmış dizilerde eksik bölümleri işaretleyip aratın. İlk kaynak ReleaseBB’dir. Dosya adı ve kalite bilgileri karşılaştırılır; bağlantı içeriği veya erişilebilirliği doğrulanmaz. Bağlantılar yalnız ilgili aç düğmesine basınca tarayıcıda açılır. Arşiv dosyaları gönderilmez; aramada yalnız dizi adı ve bölüm bilgisi kullanılır.

### MKV dil etiketleri

Mevcut ses ve altyazı dil etiketleri korunur. Eksik etiket yalnız açık ve tek anlamlı mevcut parça adından tamamlanır; belirsiz dil tahmin edilmez. Yeni dil adı eklenmez. Yalnız dili tekrarlayan eski parça adları temizlenir; yorum, SDH gibi anlamlı açıklamalar korunur. Değişiklikler MKV Merkezi’nde önizlenip onaylandığında uygulanır.


### Dosya bütünlüğü ve kopyalar

Arşiv Düzenleyici → Dosya bütünlüğü / kopyalar → Arşiv klasörü seç yolunu kullanın. Aynı içerikli kopyaları bul, adlardan bağımsız olarak aynı boyut ve SHA-256 değerine sahip dosyaları gruplar; hiçbir dosya silinmez. Bütünlük kaydı oluştur ile tüm dosyaların parmak izlerini hesaplayın ve Bütünlük kaydını kaydet ile yeni bir JSON kaydı oluşturun. Kaydı arşiv klasörünün dışında saklayın. Daha sonra Eski kayıtla karşılaştır ile değişmiş, eksik ve yeni dosyaları görün. Dosya yolları göreli tutulur; arşiv klasörü taşınabilir. Okunamayan dosyalar ayrıca bildirilir; hatalı veya durdurulan tarama başvuru kaydı olarak kaydedilemez. İlk kayıt dosyanın sağlam oynadığını kanıtlamaz; sonraki değişiklikleri tespit etmeye yarar. Bağlantılar izlenmez; ZIP/RAR içerikleri açılmaz.
