# Medya bileşeni uyumluluk kontrolleri — aşama 2

Bu PR, birinci aşamadaki salt okunur keşif katmanına ek olarak
`MedyaBilesenUyumlulugu.check_compatibility` denetimini getirir.

- FFmpeg ve FFprobe birlikte bulunmalı ve aynı **ana/alt sürüm** ailesinde olmalı.
- MKVToolNix'in üç gerekli aracı aynı sayısal sürümü bildirmeli.
- 7-Zip için `7z.exe` ve `7z.dll` birlikte bulunmalı; çalıştırılabilirin sürüm çıktısı tanınmalı.
- İstenirse çağıran tarafından sağlanan **açık asgari sürüm** uygulanır. Modül internetten “en yeni sürümü” tahmin etmez.
- Bileşenler 10 saniye sınırıyla sorgulanır; eksik, hatalı ve uyumsuz durumlar ayrı döner.
- Kurulum, indirme, dosya değiştirme, PATH güncellemesi ve otomatik araç seçimi **yoktur**.

**Güven sınırı:** PATH üzerinden bulunan EXE'nin sürüm yanıtı güvenilir
yayıncı veya SHA-256 kanıtı değildir. Gerçek yürütme ortamına bağlamadan
önce indirme kaynağı/imzası/yayıncı politikası, dosyaya müdahale engelleri,
atomik kurulum ve geri alma ayrıca uygulanmalıdır.

Test: `python -m unittest discover -s tests -p "test_media_component_compatibility.py" -v`.
Testler geçici sentetik dosyalar ve sahte süreç yanıtlarıyla çalışır; gerçek
programları başlatmaz.

Paket boyutu henüz değişmez ve `BilesenYollari`, PyInstaller, Setup,
imzalı güncelleme ve kişisel veriler aynen korunur.
