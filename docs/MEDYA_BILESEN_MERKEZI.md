# Bileşen Merkezi: sistem araçlarını denetle (aşama 4)

MediAsist'in mevcut **Bileşenler ve sağlık kontrolü** ekranına
`Sistem araçlarını denetle` eklendi.

Düğmeye basılınca bağımsız bir Qt iş parçacığı aracılığıyla
`MedyaBilesenGorunum.scan_external_components` çağrılır.
Bu işlem FFmpeg/FFprobe, MKVToolNix ve 7-Zip adaylarının
dosya grubu, sürüm ve tutarlılık kontrollerini yapar.

- Denetim kullanıcı eylemiyle başlar, otomatik kurulum yapmaz.
- Mevcut bileşen tablosu korunur; sistem araçlarının tanı satırları
  tabloya eklenir. Bulunan yollar açıklama aracında görülür.
- Aynı anda ikinci denetim başlatılamaz; tarama arayüzü kilitlemez.
- `Uyumlu aday` ifadesi yalnızca keşif durumudur. **Aktif olarak
  kullanılıyor, yayıncısı doğrulandı ya da indirilmeye hazır** anlamına
  gelmez.
- Mevcut `Eksik bileşenleri tamamla` işlemi değiştirilmedi: hâlen
  mevcut imzalı MediAsist kurulumunu onarır.
- Şu anda `PINNED_CATALOG` boş olduğundan ayrı bileşen indirme ve
  hazırlama işlevi kullanıcıya açılmadı.

## Doğrulama

`python -m unittest discover -s tests -p test_media_component_center.py -v`

Önceki aşamalardaki keşif, uyumluluk ve staging testleri de çalıştırılmalı.
Windows Qt arayüzü, 800×600/1024×768 ve boş/bozuk araç senaryolarında
görsel kabul gerektirir. CI'nin başarı sonucu gerçek EXE kurulum testi
yerine geçmez.

## Sonraki aşama

Resmî dağıtım varlıklarını hash/sürüm/lisans açısından sabitle, kontrollü
`.7z` / kurulum-exe ayıklama yöntemini güvenlik incelemesinden geçir,
güvenilir gerçek Windows smoke/upgrade testlerini tamamla, sonra
`BilesenYollari` yönlendirmesini ve PyInstaller hafif paketlemeyi ayır.
