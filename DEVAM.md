# Devam notu — 19 Ekim 2026

## Çalışan sürüm

Kullanılan uygulama masaüstündeki MediAsist klasörüdür. Bu depo o klasördeki güncel uygulama kaynaklarıyla karşılaştırılarak hazırlanmıştır. Kullanıcı istemedikçe her değişiklikte ZIP üretilmez; kontrol edilen değişiklikler masaüstündeki uygulamaya uygulanır. Orijinal V24 klasörü korunur.

Son tamamlananlar: E01 için S01 varsayımı; mini dizi / tek sezon / belgesel klasör profili; otomatik dizi/sezon yılı alma; aynı adlı dizileri kanal/tarihle ayırma; codec, ses kanalı ve yayıncı biçimleri; toplu bilgi düzenleme; işlem sonrası liste temizliği; klasörün içine tekrar klasör açılmasının düzeltilmesi ve açık hedef seçimi; uygulama içi video önizleme.

## 20 Ekim'de devam

1. Kullanıcının gerçek kullanımında son arşiv akışını doğrula: kaynak klasörün yanında hedef, ayrı hedef seçimi, mini dizi ve çok sezonlu profil, altyazı eşleri ve çakışma. Dosyaya yazmadan önce hedef önizlemesini incele.
2. Son eklenen özelliklerin çalışma sırasında kullanılan kontrol senaryolarını kalıcı testlere taşı: sezonu yazılmamış bölüm adları, yayıncı ayırıcıları ve tekrar okuma, tek yıllı klasör, TVmaze tarihleri, kaynak/hedef klasör ayrımı ve başarılı satırların temizlenmesi.
3. Kurulum deneyimini iyileştir: Word/Türkçe sözlük, ffprobe ve MKVToolNix erişimini anlaşılır şekilde göster. Yeni bilgisayarda yalnız kaynak + requirements kurulumunu kontrol et.
4. Gerçek Word COM bağlantısını kullanıcının Windows oturumunda doğrula; otomatik testte taklit edilen bölümün gerçek durumunu kaydet.
5. İhtiyaç varsa bağımsız çalıştırılabilir uygulama/kurulum paketi hazırla. Mevcut giriş noktası MediAsist.cmd; Python ayrı gereksinimdir.

## Bilinen sınırlar

- Otomatik yıllar ayrı Yılları otomatik bul düğmesiyle alınır; dosya eklenmesi kendiliğinden ağ sorgusu başlatmaz.
- Kaynakta olmayan tarihler boş kalır; elle girilen değerler otomatik yıl alma tarafından değiştirilmez. S00 tarihleri servis sezon verisine bağlıdır.
- Dosya adı/taşıma motoru Windows üzerinde sınanmıştır. Başka disk/konuma taşımada Windows'un yeniden adlandırma sınırları ayrıca ele alınmalıdır; güvenli kopyalama akışı henüz eklenmemiştir.
- Kaynakta kalan boş klasörler otomatik silinmez.
- TVmaze eşleştirmeleri profil kaydıyla saklanır. Kullanıcı ayarları Git'e eklenmez.

## Geliştirme alışkanlıkları

Türkçe, kısa ve kullanıcı dilinde iletişim kur. Açık zemin, lacivert/turkuaz görünümü koru. Ayrı eski V24 pencereleri açma. Eski rapor/oturum/yedekleri dağıtıma ekleme. Çalışan işlevleri koru. Başarıyla tamamlanmayan satırları listeden kaldırma. Gizli depo görünürlüğünü kullanıcı söylemeden değiştirme.
