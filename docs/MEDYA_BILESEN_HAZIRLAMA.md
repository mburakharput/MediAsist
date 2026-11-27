# Hafif bileşen hazırlama — aşama 3

Bu aşamada **kuruluma bağlı olmayan** `MedyaBilesenKurulumu.py` eklendi.

- Açık `approved=True` olmadan indirme başlamaz.
- Varsayılan `PINNED_CATALOG` **boştur**: resmî kaynakların ZIP
  paketleri, sürümleri ve SHA-256 değerleri gözden geçirilip kodda
  sabitlenmeden gerçek kullanıcıya indirme yapılmaz.
- HTTPS ve kısıtlı yayıncı hostları; yönlendirmeler tekrar doğrulanır.
- ZIP arşivinin SHA-256'sı ve **her bir içerik dosyasının** SHA-256'sı
  eşleşmeden bir kurulum yapılamaz. Dosya ve boyut sınırları var.
- Mutlak yol, dizin bileşeni, ek/tekrarlanan dosya ve bağlantılar reddedilir.
- Tam grup sürüm kontrolü tamamlanmadan canlı bileşen değişmez.
- Yalnız MediAsist'e ait kullanıcı bileşen klasörü yönetilir; Program Files,
  sistem PATH veya var olan sahipsiz klasörlere dokunulmaz.
- Doğrulanmış yeni grup hazırlanır, önceki yönetilen grup yedeklenir;
  dosya sistemi taşıma hatasında geri alma yapılır.

## Bilinçli sınırlar

Bu kod henüz Bileşenler ekranına veya `BilesenYollari` modülüne bağlı
değildir; mevcut PyInstaller, Inno Setup, Ed25519 güncelleme ve kullanıcı
verileri değişmemiştir. Bu aşama **paket boyutunu azaltmaz**.

Mevcut resmî dağıtımların bazıları ZIP değil `.7z` veya `.exe`
biçimindedir; gerçek yayıncı varlıklarını onayladıktan sonra
kütüphane/dosya çıkarma akışı kontrollü şekilde genişletilmelidir.
ZIP testleri yalnızca güvenlik ve atomik değiştirme sözleşmesini sınar.

Test:
`python -m unittest discover -s tests -p test_media_component_staging.py -v`

**Gelecek iş:** Kataloğu gerçek resmî dosya karmalarıyla doldurma,
bileşen kaynak lisanslarını ve yayıncı kanıtını doğrulama, Windows'ta
gerçek araç çalıştırma testi; sonra Bileşenler ekranı ve hafif paketleme.
