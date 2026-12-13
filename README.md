# MediAsist — Bağımsız Rust/Tauri Windows kaynağı (geçiş adayı)

Windows için medya arşivleme, adlandırma, altyazı, MKV, işlem ve kurtarma araçları. Üretim uygulaması Rust, Tauri 2 ve React/TypeScript ile derlenir; kullanıcı bilgisayarına Python veya PySide6 kurulması gerekmez. WebView2 gereklidir; FFmpeg/FFprobe, MKVToolNix ve 7-Zip ilgili işlemler için sistemde veya uygulamanın yönetilen bileşen klasöründe bulunmalıdır. Bu kaynak henüz Python sürümünün bütün özelliklerine eşdeğerliği ve temiz/yükseltme kurulumu doğrulanmış bir yayın değildir.

## Windows derleme ve test

Gerekenler: Windows x64, MSVC C++ Build Tools ve Windows SDK, Rust stable `x86_64-pc-windows-msvc`, Node.js 24.15.0 veya kilitli bağımlılıkların desteklediği daha yeni sürüm, Microsoft Edge WebView2 Runtime. Setup için Inno Setup 6. Normal geliştirme, test ve derleme için Python veya eski MediAsist kaynakları gerekmez. Sadece isteğe bağlı tarihsel karşılaştırmalar arşiv kaynaklarını kullanır.

Kök dizinde x64 Developer PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File .\Test-Windows-Regresyon.ps1
powershell -ExecutionPolicy Bypass -File .\build-windows.ps1 -Version "10.30.0" -SkipInstaller
```

`-SkipInstaller` kaldırılırsa Setup da üretilir. Derleme tarifi geçici çalışma kopyasında sürümü bütün manifestlere aktarır, kilitli bağımlılıklar kullanır, Release EXE sürümünü ve yalıtılmış çevrimdışı öz-denetimi doğrular. Çıktı `desktop-next/release/dist/MediAsist.exe`; telif bildirimi aynı klasörde bulunur. Setup çıktısı `desktop-next/release/MediAsist-<sürüm>-Setup-x64.exe`. Ortak deponun 13 Aralık 2026 tarihinde görülen MediAsist yayını 10.29.1 idi. Örnek sürüm yayın kararı değildir: yayımlanan en yüksek MediAsist sürümünden daha büyük, üç bileşenli sayısal sürüm seçilmelidir. Dört bileşenli eski etiketler güncelleme karşılaştırmasında desteklenir; yeni Rust derlemesinin sürümü üç bileşenlidir.

## PackPilot

Kökteki `build-windows.ps1` giriş noktası `-Version`, `-SkipInstaller`, `-UpdateRepository` kabul eder. PackPilot seçilen yayın deposunun ID'sini kendi güvenilir GitHub bağlantısından çözmeli ve güncel `owner/name` değerini `-UpdateRepository` olarak göndermelidir. Bu parametre URL veya ID almaz. Verilmezse `desktop-next/src-tauri/update-repository.txt` içindeki kaynak varsayılanı (`mburakharput/Software-Releases`, eski depo adı `uygulama-guncellemeleri`, aynı ID 1432141709) kullanılır. Depo ve sürüm geçici derleme kopyasında değiştirilir; özgün kaynaklar korunur. PackPilot'un gerçek adaptör algılama ve çıktı toplama davranışı ayrı doğrulama ister. Yerel portable çıktıyı Setup manifesti olarak yayımlamayın.

## Güncellemeler ve geçiş

Uygulama ortak GitHub deposunda MediAsist etiketlerini tarar. Sadece eşleşen imzalı tam Setup manifesti kabul edilir. Manifestteki EXE adı, sürüm, uygulama kimliği, boyut ve SHA-256 doğrulanır. Yeni indirme yolu doğrulanan paketi kullanıcının seçtiği klasöre kaydeder; otomatik kurulum başlatmaz. Eski Python modül yamaları Rust EXE'ye uygulanmamalıdır. Yayın deposu değişse de Ed25519 açık anahtarı sabit kalır. Özel imza anahtarlarını depoya koymayın.

Eski kurulumun Inno Setup AppId değeri korunmuştur. Bunun tek başına veri uyumluluğu garantisi olmadığına dikkat edin. Eski `%LOCALAPPDATA%\MediAsist` ve yeni Tauri uygulama veri konumu ayrıdır; Ayarlar > Eski MediAsist verileri üzerinden kullanıcı onaylı, mevcut dosyaları ezmeyen aktarım vardır. Gerçek kişisel veriler yerine yapay veriyle yükseltme kabulü yapılmalıdır.

## Kaynak düzeni

- `desktop-next/src`: React/TypeScript arayüzü ve testleri
- `desktop-next/src-tauri`: Rust motorları, Tauri IPC, güvenlik, Windows entegrasyonu
- `desktop-next/contracts`: ortak test verileri ve sözleşmeleri
- `desktop-next/packaging`: derleme, sürüm/depo hazırlama, Inno Setup
- `uygulama/Sozluk`: gömülü doğrulanmış Türkçe sözlük verisi; Python uygulaması değildir
- `tasarim`: marka kaynakları ve üçüncü taraf lisansları
- `docs/legacy`: önceki mimariye ait kabul betiklerinin tarihsel kopyaları

`desktop-next` yolu mevcut kaynak, Tauri ve PackPilot sözleşmelerini bozmamak için korunmuştur. Python sidecar ve geliştirme adaptörü kaldırılmıştır. Bazı tarihsel karşılaştırma testleri yalnızca test derlemesinde bulunur ve varsayılan çalıştırmada atlanır. GitHub Windows CI yalnızca manuel `workflow_dispatch` ile çalışır, kaynak ve testleri derler, imzasız aday yapıtı yükler; otomatik PR tetiklemesi veya yayınlama yoktur.

Güncel geçiş durumu ve yayın öncesi engeller: [docs/RUST-GECIS-TAMAMLAMA.md](docs/RUST-GECIS-TAMAMLAMA.md).
