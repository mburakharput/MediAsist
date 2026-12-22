<p align="center">
  <img src="desktop-next/src-tauri/icons/128x128@2x.png" alt="MediAsist Logo" width="96" height="96" />
</p>

<h1 align="center">MediAsist</h1>

<p align="center">
  <strong>Windows için Rust, Tauri 2 ve React/TypeScript ile geliştirilmiş dizi/film adlandırma, medya arşiv düzenleme, altyazı ve MKV işlem asistanı.</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Rust-Stable-000000?logo=rust&logoColor=white" alt="Rust" />
  <img src="https://img.shields.io/badge/Tauri-2-FFC131?logo=tauri&logoColor=black" alt="Tauri 2" />
  <img src="https://img.shields.io/badge/React%20%2B%20TypeScript-UI-3178C6?logo=typescript&logoColor=white" alt="React TypeScript" />
  <img src="https://img.shields.io/badge/Platform-Windows%20x64-0078D6?logo=windows&logoColor=white" alt="Windows x64" />
  <img src="https://img.shields.io/badge/License-MIT-indigo" alt="MIT License" />
</p>

<p align="center">
  <a href="README.md"><img src="https://img.shields.io/badge/Dil-Türkçe-E30A17?style=for-the-badge" alt="Türkçe" /></a>
  <a href="README.en.md"><img src="https://img.shields.io/badge/Language-English-2563EB?style=for-the-badge" alt="English" /></a>
</p>

---

## Öne Çıkan Özellikler

- **Akıllı Dizi & Film Adlandırma:** Medya arşivlerindeki film ve dizi dosyalarını standart adlandırma kurallarına göre toplu düzenleme.
- **Altyazı & MKV İşlemleri:** FFmpeg/FFprobe, MKVToolNix ve 7-Zip entegrasyonu ile akış inceleme, altyazı eşleştirme ve MKV düzenleme.
- **Güvenli İşlem & Kurtarma:** Yapılan adlandırma ve arşiv işlemlerinde güvenli geri alma ve kurtarma desteği.
- **Sıfır Python Bağımlılığı:** Üretim sürümü tamamen bağımsız **Rust + Tauri 2** yerel ikili dosyası (`MediAsist.exe`) olarak derlenir; kullanıcı bilgisayarında Python kurulu olması gerekmez.

---

## Geliştirme & Windows Derleme

> **Gereksinimler:** Windows x64, MSVC C++ Build Tools & Windows SDK, Rust (`x86_64-pc-windows-msvc`), Node.js 24+, Microsoft Edge WebView2 Runtime. *(Kurulum paketi için Inno Setup 6; medya işlemleri için FFmpeg/FFprobe, MKVToolNix ve 7-Zip.)*

```powershell
git clone https://github.com/mburakharput/MediAsist.git
cd MediAsist

# Regresyon testlerini çalıştırın
powershell -ExecutionPolicy Bypass -File .\Test-Windows-Regresyon.ps1

# Taşınabilir Release EXE derleyin
powershell -ExecutionPolicy Bypass -File .\build-windows.ps1 -Version "10.30.0" -SkipInstaller
```
*(`-SkipInstaller` parametresini kaldırırsanız Inno Setup kurulum dosyası da üretilir.)*

---

## Proje Yapısı

```text
MediAsist/
├── desktop-next/                # Rust/Tauri 2 çekirdeği ve React/TypeScript arayüzü
├── uygulama/                    # Uygulama modülleri ve destek kaynakları
├── tasarim/                     # Arayüz ve simge tasarım varlıkları
├── docs/                        # Teknik belgeler ve mimari notlar
├── build-windows.ps1            # Windows sürüm ve derleme betiği
└── Test-Windows-Regresyon.ps1   # Windows regresyon test betiği
```

---

## İndirme

Yayınlanmış Windows kurulum paketleri için [Software Releases](https://github.com/mburakharput/Software-Releases) deposunu ziyaret edin.

---

## Lisans

Bu proje [MIT Lisansı](LICENSE) altında lisanslanmıştır.
