# Hafif medya bileşenleri — aşamalı geçiş

Bu değişiklik **yalnızca salt okunur keşif katmanını** ekler. Mevcut
`BilesenYollari.find_tool`, `MEDIASIST_BUNDLED_ONLY`, PyInstaller aracı
paketleme, kurulum ve imzalı güncelleme davranışları değiştirilmemiştir.
Bu PR **henüz paket boyutunu azaltmaz**.

## Bileşen grupları

- FFmpeg: `ffmpeg.exe` ve `ffprobe.exe` aynı dizinde olmalı.
- MKVToolNix: `mkvmerge.exe`, `mkvpropedit.exe`, `mkvextract.exe`.
- 7-Zip: `7z.exe` ve `7z.dll`.

`MedyaBilesenleri.inspect_component` her aday dizini dosya bütünlüğü
(tam grup) ve 10 saniye sınırlandırılmış sürüm komutuyla denetler.
Sürüm çıktısı anlaşılamayan, eksik veya çalışmayan araçlar hazır sayılmaz.
Keşif bir güven/uyumluluk veya yayıncı imzası garantisi değildir.

## Sonraki işler (ayrı PR)

1. Sağlık/uyumluluk doğrulaması, sürüm politikası ve kurulum kaynağı doğrulaması.
2. İsteğe bağlı, **kullanıcı onaylı**, resmî kaynaktan SHA-256 doğrulamalı
   indirme; yalnız uygulamaya ait `LocalAppData/MediAsist/components` altında
   atomik hazırlık ve güvenli geri alma. Kurulu sistem araçlarına yazma yok.
3. Bileşenler ekranında durum, tanı, indirme/onarım ve açık hata geri bildirimi.
4. Medya çalıştırıcılarını, mevcut testleri ve `--dogrula` sağlık kontrolünü
   yeni çözümleyiciyle uyumlu hale getirme; RAR/FFmpeg/MKV doğrulaması.
5. Son olarak PyInstaller ve Setup'tan büyük araçları kaldırma; temiz Windows
   VM'de çevrimdışı/çevrimiçi, yükseltme, iptal ve veri koruma kabul testleri.

**Güvenlik:** PATH üzerinde bulunan her EXE'yi otomatik çalıştırmak veya
indirmek güvenli kaynak doğrulamasının yerini tutmaz. Gelecekte gerçek
uygulama bağlanmadan önce aday yolun/yayıncının güven politikası tamamlanmalıdır.
