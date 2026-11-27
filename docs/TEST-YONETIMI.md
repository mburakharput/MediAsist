# Genel regresyon başlatıcısı

Tam MediAsist kaynak regresyonunu proje kökünden PowerShell ile çalıştır:

```powershell
.\Test-Tam-Regresyon.ps1
```

Başlatıcı Python 3.13'ü, yoksa Python 3.14'ü seçer ve sürümü yazdırır. `-InstallDependencies`, tam test/build gereksinimleri için `requirements-build.txt` dosyasını kurar. Her `tests/test_*.py` grubu ayrı Python sürecinde çalıştırılır; ayrıca imza, manifest, güncelleme ve kullanıcı verisi sözleşmelerini kapsayan `update_tests/test_*.py` grupları da koşuya eklenir.

`test-sonuclari/regresyon-<zaman>/ozet.txt` grup başına sonucu, test sayısını, süreci çıkış kodunu ve son gözlenen testi kaydeder. Aynı klasördeki `*.stdout.log`, `*.stderr.log` ve `en-yavas-testler.txt` ayrıntılı kanıttır. Qt testinde `OK` görülse bile süreç çıkış kodu sıfır değilse grup geçmez.

Bu, desteklenen tek genel regresyon başlatıcısıdır. Setup/EXE temiz kurulum, yükseltme, imza ve geri alma kabulinin yerine geçmez. Windows paketleme kontrolü için `docs/WINDOWS-KABUL.md` belgesini kullan.
