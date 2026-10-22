# Devam notu — 19 Ekim 2026

## Çalışan sürüm

Kullanılan uygulama masaüstündeki MediAsist klasörüdür. Bu depo o klasördeki güncel uygulama kaynaklarıyla karşılaştırılarak hazırlanmıştır. Kullanıcı istemedikçe her değişiklikte ZIP üretilmez; kontrol edilen değişiklikler masaüstündeki uygulamaya uygulanır. Orijinal V24 klasörü korunur.

Son tamamlananlar: E01 için S01 varsayımı; mini dizi / tek sezon / belgesel klasör profili; otomatik dizi/sezon yılı alma; aynı adlı dizileri kanal/tarihle ayırma; codec, ses kanalı ve yayıncı biçimleri; toplu bilgi düzenleme; işlem sonrası liste temizliği; klasörün içine tekrar klasör açılmasının düzeltilmesi ve açık hedef seçimi; uygulama içi video önizleme.

## Güncel ilerleme

- GitHub'daki daha yeni Profiller.py değişiklikleri korundu: köşeli parantezli yayıncılar ve eksik teknik bilgilerin ffprobe ile tamamlanması.
- Depodaki eksik başlatıcı, bağımlılık listesi, logo/simgeler, açıklamalar ve otomatik testler tamamlandı.
- E01, codec/kanal/yayıncı, tek yıllı klasör, otomatik yıllar, hedef klasör ve liste temizliği için kalıcı regresyon testleri eklendi.
- Kurulum durumu ekranı eklendi: Python/Windows, ffprobe, MKVToolNix, Word bağlantısı ve video bileşenlerini gösterir.

- Python olmadan açılan MediAsist.exe taşınabilir paketleme akışı eklendi; görseller ve sözlükler kaynak klasöründen, kullanıcı verileri EXE yanından okunur.
- Paket doğrulamasında Python/PYTHONPATH olmadan menüler, sözlükler, Word köprüsü ithalatı ve gerçek video karesi kontrol edilir. Gerçek Word işlemi bu doğrulamada başlatılmaz.

## Sıradaki işler

1. Kullanıcının gerçek kullanımında son arşiv akışını doğrula: kaynak klasörün yanında hedef, ayrı hedef seçimi, mini dizi ve çok sezonlu profil, altyazı eşleri ve çakışma. Dosyaya yazmadan önce hedef önizlemesini incele.
2. Kalıcı test kapsamını yeni kullanım örnekleriyle genişlet: sezonu yazılmamış bölüm adları, yayıncı ayırıcıları ve tekrar okuma, tek yıllı klasör, TVmaze tarihleri, kaynak/hedef klasör ayrımı ve başarılı satırların temizlenmesi.
3. Yeni bilgisayarda yalnız kaynak + requirements kurulumunu kontrol et; Kurulum durumu ekranının yol gösterdiğini doğrula.
4. Gerçek Word COM bağlantısını kullanıcının Windows oturumunda doğrula; otomatik testte taklit edilen bölümün gerçek durumunu kaydet.
5. Taşınabilir EXE sürümünü kullanıcının günlük akışında ve temiz bir Windows bilgisayarında doğrula. Yeni kaynak değişikliğinde EXE yeniden derlenip masaüstüne aktarılmalı; yalnız .py güncellemek paketlenmiş kodu değiştirmez.

## Bilinen sınırlar

- Otomatik yıllar ayrı Yılları otomatik bul düğmesiyle alınır; dosya eklenmesi kendiliğinden ağ sorgusu başlatmaz.
- Kaynakta olmayan tarihler boş kalır; elle girilen değerler otomatik yıl alma tarafından değiştirilmez. S00 tarihleri servis sezon verisine bağlıdır.
- Dosya adı/taşıma motoru Windows üzerinde sınanmıştır. Başka disk/konuma taşımada Windows'un yeniden adlandırma sınırları ayrıca ele alınmalıdır; güvenli kopyalama, SHA-256 ve geri alma akışı eklenmiştir; gerçek harici disk/bağlantı kopması denemeleri ayrıca yapılmalıdır.
- Kaynakta kalan boş klasörler otomatik silinmez.
- TVmaze eşleştirmeleri profil kaydıyla saklanır. Kullanıcı ayarları Git'e eklenmez.

## Geliştirme alışkanlıkları

Türkçe, kısa ve kullanıcı dilinde iletişim kur. Açık zemin, lacivert/turkuaz görünümü koru. Ayrı eski V24 pencereleri açma. Eski rapor/oturum/yedekleri dağıtıma ekleme. Çalışan işlevleri koru. Başarıyla tamamlanmayan satırları listeden kaldırma. Gizli depo görünürlüğünü kullanıcı söylemeden değiştirme.


## 22 Ekim 2026 güncellemesi

Raporun B01–B16 düzeltmeleri uygulandı. ZIP içe aktarma, otomatik dizi/bölüm tanıma, çalışma alanına göre sürükleme, dosya listesi, doğrulanmış geçmiş işlem geri alma, güvenli başlık kopyası, kalıcı yedekler ve test izolasyonu eklendi. Gerçek kullanıcı arşiviyle otomatik işlem yapılmadı. Gerçek Word COM, temiz bilgisayar ve fiziksel farklı disk kesintisi kabul testleri hâlâ ayrı ortam doğrulamasıdır.

22 Ekim ek düzeltme: İsimlendirme’ye eklenen ZIP artık Arşiv Düzenleyici’ye yönlenmez; kendi listesinde açılır. Çıktı ZIP yanında ZIP adı klasörüne hazırlanır. Film ZIP’leri dizi servisine gönderilmez. Her iki ekranın ZIP seçme/sürükleme ve birlikte altyazı taşıma regresyonları eklendi; toplam 108 test geçti.

22 Ekim RAR desteği: RAR/solid/parçalı RAR güvenli akışa eklendi; tüm ekranlarda seçme ve sürükleme çalışır. 16 yeni RAR testi ve gerçek üretilmiş arşiv doğrulamaları eklendi. rarfile 4.5 kaynakta ISC lisansıyla bulunur; bilgisayardaki UnRAR/7-Zip açıcıları kullanılır. Kullanıcının gerçek RAR arşivleri değiştirilmedi.

22 Ekim MKV konsol düzeltmesi: MKVIslem.run ve KurtarmaV2.inspect_mkv çağrılarına CREATE_NO_WINDOW eklendi. MKV çağrıları standart girdiyi devre dışı bırakır, sonuç/hata yakalama sürer. Gerçek Windows alt işlem konsolsuzluk testi, hata/zaman aşımı kontrolleri ve 20 entegrasyon testi geçti.
