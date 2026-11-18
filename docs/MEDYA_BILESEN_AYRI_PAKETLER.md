# Hafif kurulum — bağımsız medya bileşen paketleri

Bu ek araç, mevcut SHA-256 ile sabitlenmiş `build-dependency.json`
listesinden **üç ayrı ZIP adayı** üretir. Kullanıcının bilgisayarında
hiçbir programı aramaz, kurmaz, değiştirmez ve internete bağlanmaz.

Kaynak bileşenler önce mevcut CI veya üretim sürecinde
`paketleme/araclar` dizinine doğrulanmış şekilde hazırlanmış olmalıdır.

```powershell
py -3 packaging/build_component_bundles.py
```

Varsayılan çıktı (Git'e eklenmeyen üretim çıktısı):
`component-bundles/MediAsist-ffmpeg-reviewed.zip`,
`MediAsist-mkvtoolnix-reviewed.zip`,
`MediAsist-7zip-reviewed.zip` ve `review-candidates.json`.

- ZIP'ler yalnız manifestteki isimleri ve **tam SHA-256 eşleşen**
  dosyaları içerir; ek kullanıcı verisi paketlenmez.
- Her ZIP dosyası kendi sürümü ve hash özetiyle kaydedilir.
- MKVToolNix üçüncü taraf lisans notları da korunur; alt klasördeki
  lisans dosyaları güvenli düz dosya adlarına dönüştürülür
  (`licenses--Boost-1.0.txt` gibi).
- Çıktılar tekrar üretilebilir: sabit ZIP zamanları ve sıralı kayıtlar.
- Bu üretim **Setup EXE'si oluşturmaz**, imzalı MediAsist güncellemesine
  karışmaz ve Release yayınlamaz.

**Önemli:** `review-candidates.json` bir **taslak rapordur**, canlı indirme
kataloğu değildir. İndirme URL'leri kasıtlı olarak yoktur. `PINNED_CATALOG`
hâlâ boştur. Araçları kullanıcının bilgisayarına dağıtmak için gerçek
resmî kaynak/sürüm/lisans incelemesi, katalog onayı ve gerçek Windows
çevrimdışı/çevrimiçi kabul testleri gereklidir.

Test:
`python -m unittest discover -s tests -p test_media_component_bundles.py -v`
