# MediAsist Rust — Düzeltme 05 (PackPilot test uyumluluğu)

- Önceki test günlüğündeki E0425 hatalarının kaynak nedeni: release-only arşiv API'lerinin debug derlemesinde koşulsuz çağrılması.
- `desktop-next/src-tauri/src/commands/release_mkv.rs`: üç release-only giriş noktası aynı `not(debug_assertions)` koşuluna alındı. `mkvs_in_folder` release ve unit test derlemelerinde tutuldu (`any(not(debug_assertions), test)`). Mevcut iptal testi ve release IPC kayıtları korunuyor. Arşiv API'leri debug IPC'ye açılmadı. Testler atlanmadı.
- Kaynaktaki 10 ortak sözleşme fixture dosyası ve Türkçe sözlük mevcut. ZIP'in tam kökü korunmalı; `desktop-next/src-tauri` tek başına seçilmemeli.
- Cargo/Tauri/npm sürümleri, güvenilir açık anahtar ve yayın/bundle ayarları değiştirilmedi.

## Windows doğrulama

Tam ZIP'i açıp kök klasörde, Visual Studio x64 Developer PowerShell ile:

```powershell
cargo test --locked --manifest-path desktop-next/src-tauri/Cargo.toml
```

Test geçerse PackPilot ile tam ZIP'i seçip normal test ve paket adayını oluşturma aşamalarına devam edin. Kaynak Cargo ve Tauri sürümü 0.1.0; test için eşleşen sürümü seçin. Mevcut README'deki prototip/yayın uyarıları geçerlidir; gerçek yayına onay verilmedi.

Bu ortamda Cargo, rustc ve Windows bulunmadığı için Rust derlemesi ve testleri çalıştırılmadı. Koşullu derleme düzeltmesi statik olarak incelendi; başka derleyici hatalarının bulunmadığı iddia edilmez.
