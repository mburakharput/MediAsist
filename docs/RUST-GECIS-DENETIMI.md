> Tarihsel Düzeltme 16 raporu. Güncel durum için [Düzeltme 17 raporuna](RUST-GECIS-TAMAMLAMA.md) bakın.

# Rust geçişi — Düzeltme 16 / yayın öncesi aday

## Dayanak ve değişiklik sınırı

Temel: `MediAsist-Rust-Eslesme-Duzeltme-15.zip`. Eski Python kaynağı: `mburakharput/MediAsist`, `main`, `ba339dd5ac6d8ac2588c0caee955a9a489acd53e` (488 dosyalı depo ağacı). Önceki repo kontrolünde açık Python PR'ları vardı, son görülen Windows CI sonuçları başarısız/iptal edilmişti. Ortak yayın deposu ID 1432141709 artık `mburakharput/Software-Releases` adında. 13 Aralık 2026'da sorgulanan dokuz yayında tek MediAsist kararlı etiketi `MediAsist-v10.29.1` idi (27 Kasım 2026). Manifest ve `.sig` ek adları mevcut; doğrudan içerikleri eklentiden alınamadığı için gerçek yayın imzasının yeni EXE'deki sabit anahtarla eşleştiği doğrulanmadı. GitHub'a yazılmadı, yeni dal/yayın oluşturulmadı, kurulu uygulama ve kullanıcı verileri açılmadı.

## On iki aşama

| Aşama | Durum ve kanıt | Kalan kabul |
|---|---|---|
| 1. Özellik eşdeğerliği | README, dosya ağacı, Rust release IPC listesi ve kaynak modülleri düzeyinde karşılaştırma | Eski ve yeni uygulamanın bütün kullanıcı akışlarının birebir kabulü |
| 2. Eksik işlevler | Güncelleme indirme kodu ve iki arayüz giriş noktası eklendi; mevcut işlevler silinmedi | Eski geniş Türkçe sözlük ve gelişmiş altyazı/oturum akışları, çevrimiçi bileşen kurulumunun tam eşdeğerliği |
| 3. Güncelleme | Uygulamaya özgü sayfalı yayın arama, kesin manifest/hex imza adı, allowlist yönlendirme, SHA-256/boyut doğrulamalı kullanıcı seçimli indirme. Python yaması varsayılan olarak kapalı. | Canlı GitHub, gerçek yayın anahtarı, Windows ağ/IPC kabulü; otomatik kurulum yok, kullanıcı doğrulanmış dosyayı elle açar |
| 4. Kullanıcı verisi | Mevcut güvenli kopyalama/import ve DPAPI korunuyor; tarihsel ve yeni veri kökü ayrımı belgelendi | Yapay verilerle gerçek eski Setup -> Rust Setup ve oturum/anahtar/profil uyumluluğu. Var olan yeni dosyalar ezilmez. |
| 5. Python adaptörü | Release IPC'de Python title/provider komutları bulunmuyor. Tarihsel debug/karşılaştırma adaptörü korunuyor. | Bağımsız Rust debug akışı ve kalan Python karşılaştırmalarına eşdeğer kanıt sonrası kaldırma |
| 6. Testler | Sessiz erken dönüşlü iki tarihsel test açıkça ignored/önkoşullu yapıldı; bağımsız imzalı manifest fixture ve yeni Rust/React testleri eklendi | Yeni Rust/Vitest testlerinin Windows'ta yürütülmesi; tüm eski test davranışlarının kapsanması |
| 7. Temizlik | Eski geçersiz Stage5/12 betikleri tarihsel metin olarak taşındı; kök ignore ve README eklendi; sözlük/lisanslar korundu | Kullanılmayan debug modülleri/lisanslarının köken incelemesi; Tauri üretilebilir şemalar temiz checkout'ta doğrulandıktan sonra kaldırılabilir |
| 8. Dinamik yapılandırma | `-Version`, `-UpdateRepository` geçici kopyada uygulanıyor; sabit açık anahtar korunuyor; öz-denetim depo/sürüm kontrolü | PackPilot ID çözümlemesi ve parametreyi gerçekten aktardığının kanıtı |
| 9. PackPilot | Kök `build-windows.ps1` giriş noktası; canonical nested tarif, `-SkipInstaller` korunuyor | PackPilot'un güncel sürümünde gerçek algılama, çıktı toplama ve Portable/Setup üretimi |
| 10. CI | Manuel tetiklenen Windows test/derleme iş akışı; yalnız okuma izni, yayınlama yok | Actions çalıştırma sonucu |
| 11. Dokümantasyon | Kök README, derleme/test, eski dosya ve sözlük kaynak notları | Tam kullanıcı kılavuzu ve özellik matrisi kabulü |
| 12. Regresyon ve yükseltme | Bu Linux ortamında Node build hazırlık 4/4, TypeScript sözdizimi ve fixture doğrulaması | Windows full regression, Release EXE, Setup, gerçek veri yerine yapay yükseltme testleri; yayımlama kapısı henüz geçilmedi |

## Özellik alanları ve doğrulanması gerekenler

- Arşiv/adlandırma: native Rust plan, metadata, taşıma, geri alma, otomatik yapım türü seçimi mevcut. Düzeltme 15'teki tür kanıtı sınırları (MKV iç başlık/üst klasör kanıtı ve canlı aday doğruluğu) sürüyor.
- Altyazı: SRT/SUB, dönüşüm, kalite, eşleştirme, waveform, çeviri ve sözlük motoru için kaynak/IPC mevcut. Python'daki geniş TDK sözcük dizini, bazı ileri seviye oturum/öneri akışları ve canlı Word/video kabulü için eşdeğerlik kanıtı eksik.
- MKV: analiz/remux/dil/başlık/çıkarım/birleştirme/kesit native Rust akışında. Gerçek araç ve çoklu dosya iptal testleri Windows kabulünde tekrarlanmalı.
- Kurtarma ve veri: mevcut korumalı yayınlama/geri alma ve dosya tabanlı içe aktarım korunuyor. Eski uygulamanın `%LOCALAPPDATA%\MediAsist` verisi yeni Tauri kimliğinin veri kökünden farklı olabilir; aynı AppId yalnız Setup kimliğidir. Eski ayar dosyaları, DPAPI adları ve oturumların yeni arayüzde gerçekten okunması ayrıca test edilmelidir. Bir dosyanın kopyalanması özelliğin eşdeğer kullanıldığı anlamına gelmez.
- Medya bileşenleri: yerel ZIP doğrulama/sistem algılama mevcut; otomatik çevrimiçi bileşen kurulumuna eşdeğerlik henüz kabul edilmedi.
- Güncellemeler: Rust EXE için tam imzalı Setup hattı; eski Python modülü yaması yeni EXE'ye uygulanmaz. Kullanıcı onayından sonra kaydetme var; otomatik yükseltme/uygulama kapatma yok. Kaydedilen dosyayı kullanıcı elle başlatır. Doğrulanmış Setup'ın PE ve Windows yükseltme kabulü yapılmalıdır.

## Windows üzerinde yayın öncesi kapı

1. ZIP'i yeni boş klasöre aç; gerçek kullanıcı profili yerine izole Windows test hesabı/VM kullan.
2. `powershell -ExecutionPolicy Bypass -File .\Test-Windows-Regresyon.ps1 -Build -Version "10.30.0"` ile kilitli frontend, Rust testleri, Release derleme ve öz-denetimi çalıştır. `-Setup` ekleyerek kurulum dosyasını da üret. Sürüm örnektir, yayın öncesi güncel etiketi tekrar kontrol et.
3. PackPilot ile aynı hedef sürüm ve yayın deposunu seçip Portable ve Setup üret. EXE sürümü, arayüz sürümü, updater sürümü, updater repo bilgisi ve Setup kimliğini karşılaştır.
4. İzole VM'de eski Python Setup'ı kur; yapay ayarlar, şifrelenmiş test tokenı, adlandırma profili, önbellek, günlük ve oturum oluştur. Kaynak özetlerini kaydet. Rust Setup yükseltmesi, kullanıcı onaylı import, yeni dosyalar ve eski yedekleri doğrula. Geri dönüş testi yap; hiçbir kişisel veri veya anahtar depoya yüklenmez.
5. İmzalı Setup indirme testini ayrı test yayını/anahtarıyla yürüt. Hatalı imza, yanlış boyut/hash, yanlış uygulama etiketi, eksik manifest, aynı adlı hedef dosya ve bağlantı kesilmesi durumlarında EXE yayımlanmamalı. Üretim özel anahtarını testlerde kullanma.
6. `main` değiştirilmeden önce eski SHA'yı arşiv dalı/etiketinde koru. Yeni Rust kaynağını ayrı dal/PR olarak incele; eski açık PR'ları yeni mimariye otomatik birleştirme. Eski Python kaynaklarını sadece yeni dalın ağacından kaldır. Main'e geçişi ancak test kanıtları ve kullanıcı onayından sonra yap.

## Gerçek yerel test sonuçları

- Node `npm run test:build-version`: 4/4 geçti (Node v22.16.0 ile yalnız yerleşik API'ler kullanan testler).
- TypeScript derleyici parser: 45 TS/TSX dosyası, sözdizimi hatası yok. Bu tam tür kontrolü değildir.
- Bağımsız test fixture: Ed25519 imza, SHA-256 ve boyut Python cryptography/stdlib ile doğrulandı; üretim anahtarı yok. Rust implementasyonunun testi Windows'ta çalıştırılmalıdır.
- Windows workflow YAML parse edildi; yalnız workflow_dispatch ve contents:read denetlendi.
- `npm ci --offline`: ENOTCACHED; bağımlılıklar önbellekte bulunmuyor. Ortamdaki Node sürümü ayrıca bazı bağımlılıkların asgari sürümünden düşük.
- Cargo/rustc/PowerShell ve Windows ortamı yok: Rust testleri, gerçek IPC, tam TS typecheck/Vitest, Windows derleme, Setup ve yükseltme kabulü çalıştırılmadı. Yeni ağ/indirme kodu yayın öncesinde Windows üzerinde denetlenmelidir.
