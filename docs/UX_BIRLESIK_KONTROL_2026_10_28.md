# Birleşik UX kontrolü — 28 Ekim 2026

Ana dal değiştirilmedi: 92feb209a14e911a762978610aeb313920142be6.
Kontrol kopyası: integration-check; kullanıcı dosyaları ve kurulu uygulama kullanılmadı.

Birlikte denenenler: #44 (ve onun ataları #38/#41/#42/#43), #39 MKV sekmeleri, #40 arşiv tam yolları, #36 geçmiş araması ve Türkçe harf düzeltmesi.

13 ilgili test dosyasında 102 test, başarısız dosya sayısı 0, atlanan test sayısı 0. Ayrıntılı kayıt combined-results.json; dosya başına verify-*.log.

- MKV: sekme değişince işlem başlamaması, açık dosya seçimi zorunluluğu, temizleme/ayıkla ayrımı ve medya dışa aktarımı.
- Arşiv: kaynak/hedef tam yolları, çakışma/geri alma, eksik kaynaklar, sentetik dosyaların korunması.
- İsimlendirme: katlanabilir seçenekler, profil ve canlı önizleme, tarih/başlık bilgileri.
- Stüdyo: sabit yatay alanlar, ortak araçların etkin sütuna yönlenmesi, Ctrl+Z, uyarı simgeleri.
- Çeviri: bağlantı formu ve oturumluk bilgilerin ayrımı; ağ isteği veya canlı çeviri yok.
- Geçmiş: Türkçe İ/I/ı araması, temizleme/yenileme, salt okunur günlükler. Hata önce üretildi; dört test düzeltmeyle geçti.

Git merge-file ile #36 ve #40 aynı kaynak dosyada çatışmasız birleştirildi; üretilen içerik test edilen kaynakla aynı. PR36 özgün CRLF satır sonları korunarak 15 ek/1 silme kaynak satırına indirildi; arşiv değişikliği PR36'ya taşınmadı.

Windows: #43 koşusu 40690139014 başarılı; #44 koşusu 40691581870 başarılı. PR36 son düzeltme başı 819ee19c0b1ca56707895308e36fafca8a1ff779; son Windows kontrolü başarılı.

## Kalan çıkış koşulları
- PR'ların bağımlılık sırasıyla ana dala alınması; PR36 son Windows sonucu başarılı.
- Ana dal üzerinde kapsamlı Windows testleri ve sentetik yeniden kurulum/veri koruma kontrolü.
- #22 güncelleme ön kontrolünün son ana dala uygunluğu; manifest/özet/imza ve tam kurulum seçimi.
- Çeviri hesabı hazır olunca canlı sağlayıcı/kalite karşılaştırması ve seçili satır çevirisi. Kullanıcı önce bağlantı ekranını istemiştir; hesap yokken altyazı dışarı gönderilmez.
- Tüm çıkış koşulları bitmeden paket/etiket/yayın yok. Yeni kurulum veya yayın oluşturulmadı.


## Güncelleme ön kontrolü ek doğrulaması
PR22 yeniden incelendi. Runtime girdileri/uygunsuz modül adlarının yanlış uygun sayılması önce testle üretildi. Silme/tür değişiklikleri ve modül sınırı da eklendi. 13 test başarılı; mevcut 7 imzalı yama testi özel geçici klasörde sentetik anahtarlarla başarılı. Gerçek anahtar okunmadı, paket oluşturulmadı. Son commit 0e8f972f1aaf45dfff0e2439c3676330522c8f2e; CI bekleniyor. PR36 son Windows kontrolü başarılı.


## Tek aday dalı
Mevcut PR başları çok ebeveynli bir birleşim commitinde korunur; kaynak değişiklikler yeniden oynatılmaz. Aday PR yalnız test çalıştırır, ana dal/kurulum/paket/yayın değişmez. Bu aday üzerindeki kapsamlı Windows test sonucu ayrıca beklenir.


## Büyük altyazı ve erişilebilirlik
5.000 satırlık sentetik Türkçe altyazı açıldı, son satır seçildi ve kaynak baytları korunarak doğrulandı. Yerel ölçüm: yükleme 0,279 saniye, son satıra seçim 0,006 saniye; bu bir genel donanım performans garantisi değildir. large-subtitle-result.json. Görsel başlığı kaldırılan kapsam kutusuna ekran okuyucu adı ve açıklayıcı tooltip eklendi; yerleşim değiştirilmedi.
