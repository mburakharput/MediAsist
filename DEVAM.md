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
- Dosya adı/taşıma motoru Windows üzerinde sınanmıştır. Başka disk/konuma taşımada Windows'un yeniden adlandırma sınırları ayrıca ele alınmalıdır; güvenli kopyalama akışı henüz eklenmemiştir.
- Kaynakta kalan boş klasörler otomatik silinmez.
- TVmaze eşleştirmeleri profil kaydıyla saklanır. Kullanıcı ayarları Git'e eklenmez.

## Geliştirme alışkanlıkları

Türkçe, kısa ve kullanıcı dilinde iletişim kur. Açık zemin, lacivert/turkuaz görünümü koru. Ayrı eski V24 pencereleri açma. Eski rapor/oturum/yedekleri dağıtıma ekleme. Çalışan işlevleri koru. Başarıyla tamamlanmayan satırları listeden kaldırma. Gizli depo görünürlüğünü kullanıcı söylemeden değiştirme.
