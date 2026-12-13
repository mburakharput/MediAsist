# Düzeltme 17 — bağımsız Rust kaynak adayı

Temel: Düzeltme 16. GitHub yalnızca okundu; kaynak deposu main SHA ba339dd5ac6d8ac2588c0caee955a9a489acd53e. Kurulu uygulama ve gerçek kullanıcı verilerine erişilmedi.

## Uygulananlar

- Python sidecar ve Rust Python IPC adaptörü kaldırıldı. Geliştirme modunda başlık, sağlayıcı ve Türkçe denetim çağrıları yerel Rust motorlarına yönlendirildi.
- İki süreç testi artık Python yerine Rust test yürütücüsüyle çalışacak şekilde değiştirildi. Tarihsel karşılaştırma motorları yalnızca test derlemesinde tutuluyor; isteğe bağlı eski kaynaklı testler normal test akışının koşulu değil.
- Derleme hazırlığında Python yürütülebilir kaynak dosyaları kontrolü eklendi. Kaynak ağacında .py/.pyw/.pyc/.pyo dosyası yoktur.
- Eski veri aktarımı için yapay ayar, profil, önbellek, DPAPI, rapor ve oturum verilerini kapsayan, kopyaların korunması, tekrar aktarım ve eski kuralların reddi kontrolleri eklendi.
- Düzeltme 16 sürüm/depo aktarımı, imzalı Setup doğrulama ve manuel Windows CI yapısı korundu.

## Bu ortamda gerçekleştirilen kontroller

Node derleme hazırlığı testleri 5/5 başarılı. 46 TS/TSX dosyasının ayrıştırılması başarılı; bu işlem TypeScript tip denetimi değildir. npm ci --offline önbellekte eksik paketler nedeniyle tamamlanamadı. Cargo/rustc/PowerShell ve gerçek Windows kabul ortamı mevcut değil; Rust testleri (yeni olanlar dahil), Vitest, typecheck, EXE/Setup, yükseltme ve gerçek imzalı yayın indirme doğrulanmadı.

## Kalan yayın kabulü

Python uygulaması normal kaynak, geliştirme ve derleme bağımlılığı olmaktan çıkarıldı; tüm eski özelliklerin eşdeğerliği henüz kanıtlanmadı. Eski profil dosyası profiller.json korunur ancak yeni adlandirma_profilleri.json şemasına tam dönüşüm sağlanmadı. Eski inceleme oturumlarında kural kümesi değişmişse eski kararlar doğrudan uygulanmaz; yeniden inceleme gerekir. Eski tam TDK sözcük dizini ve geniş inceleme işlevlerinin eşdeğerliği, çevrimiçi medya bileşen kurulumu ve gerçek eski kullanıcı verileriyle yükseltme kabulü açıktır. Yalnızca imzalı Setup indirme kodu mevcut; kullanıcı kurulumu elle başlatır. Gerçek yayın imzası/anahtar eşleşmesi doğrulanmadı. Bu eksikler kapatılmadan eski GitHub kaynağı silinmemelidir.

## Windows kabul komutu

Kök dizinde x64 Developer PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File .\Test-Windows-Regresyon.ps1 -Build -Version "10.30.0"
```

Setup da üretilecekse `-Setup` eklenir. Sürüm örnektir; yayın öncesi ortak deponun en yüksek MediAsist sürümüne göre seçilmelidir. Testleri ve temiz kurulum/yükseltmeyi gerçek kişisel veriler yerine izole yapay test verileriyle tamamlayın.
