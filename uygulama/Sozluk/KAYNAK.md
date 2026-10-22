# TDK resmî madde listesinin tam â taraması

Kaynak dosya: https://sozluk.gov.tr/assets/index-CfZosGZJ.js
İndirme/tarama tarihi: 18 Ekim 2026
SHA-256: 3ea430a8b38439b3b91614d73b6a4bd8a4d94c00a4bcd4d409bf13f96be4c1c0

TDK'nin arayüzündeki ana sözlük otomatik tamamlama listesi JSON olarak ayrıştırılmıştır. İlköğretim/çocuk sözlüğüyle karıştırılmamıştır. Yazılım kodu çalıştırılmamış, yalnızca JSON.parse içinde gömülü veri okunmuştur. 81.051 benzersiz maddenin tamamı kontrol edilmiştir.

- Â içeren madde: 891
- Tek sözcük: 597
- Çok sözcüklü ifade: 294
- Korunan özel ad/özel ad içeren ifade: 38
- Etkin sözcük/ifade eşlemesi: 853
- Otomatik düzeltme adayı: 630
- Bağlam onayı gerektiren aday: 223

Özel isim, başlık ve kullanıcının dışladığı sözcük filtreleri ayrıca uygulanır; aday sayıları doğrudan yapılacak değişiklik sayısı değildir. Şapkasız biçimi TDK listesinde de olanlar, anlamı değişebilen köklerden türeyenler ve belirsiz karşılıklar otomatik değiştirilmez. Önceden gözden geçirilen temel yazımlar korunur.

## Tamlık sınırı

Bu sonuç, erişilen resmî JavaScript sürümündeki madde listesinin tamamıdır; canlı TDK veritabanının eksiksiz ve son hâli olduğu iddia edilmez. /data/autocomplete.json bağlantısı tekrar denendiğinde de zaman aşımına uğradı. Yeni API yalnız yetkili web arayüzüne erişim verdiğini bildirdi; normal arama sayfası da bu oturumda yüklenemedi. Bu kısıtlamalar aşılmadı. Yeni/eksik madde olup olmadığı canlı uçla karşılaştırılamadı. Tanım ve örnekler topluca indirilmedi. Listede olmayan çekimli biçimler tahminle üretilmez.

## Denetlenebilir dosyalar

- tdk_sozcuk_dizini.json: resmî arayüzdeki 81.051 madde; yardımcı sözcük/I-l/ad kontrolleri artık bu listeyi kullanır.
- Kaynak/sürüm özeti bu KAYNAK.md içinde kayıtlıdır; önceki tarama manifesti bu dağıtımda bulunmaz.
- Önceki bağımsız â maddeleri metin listesi bu dağıtımda bulunmaz; çalışma verisi aşağıdaki iki JSON dosyasıdır.
- tdk_dogrulanmis_sapka.json: programın kullandığı 853 eşleme; her eşlemenin kararı ve kaynak bağlantısı.

Zemberek artık programın sözcük veya şapka kaynağı değildir. Eski Zemberek dosyaları yeni dağıtım paketine alınmaz. Reklâm resmî listede bulunmaz, reklam bulunur. Bu nedenle reklam → reklâm önerisi hiçbir kaynak üzerinden uygulanmaz; reklâm gibi kaynakta var olan ve şapkasız karşılığı kesin bulunan yazımlar da düzeltilebilir.
