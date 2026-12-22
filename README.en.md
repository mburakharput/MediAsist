<p align="center">
  <img src="desktop-next/src-tauri/icons/128x128@2x.png" alt="MediAsist Logo" width="96" height="96" />
</p>

<h1 align="center">MediAsist</h1>

<p align="center">
  <strong>A Windows assistant for TV series and movie renaming, media archive organization, subtitles, and MKV processing, built with Rust, Tauri 2, and React/TypeScript.</strong>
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

## Key Features

- **Smart TV Series & Movie Renaming:** Batch-organize movie and TV series files in media archives according to standard naming conventions.
- **Subtitle & MKV Processing:** Stream inspection, subtitle matching, and MKV editing through integration with FFmpeg/FFprobe, MKVToolNix, and 7-Zip.
- **Safe Operations & Recovery:** Safe undo and recovery support for renaming and archive operations.
- **Zero Python Dependency:** The production release is compiled as a fully standalone **Rust + Tauri 2** native binary (`MediAsist.exe`); Python does not need to be installed on the user's computer.

---

## Development & Windows Build

> **Requirements:** Windows x64, MSVC C++ Build Tools & Windows SDK, Rust (`x86_64-pc-windows-msvc`), Node.js 24+, Microsoft Edge WebView2 Runtime. *(Inno Setup 6 for the installer; FFmpeg/FFprobe, MKVToolNix, and 7-Zip for media operations.)*

```powershell
git clone https://github.com/mburakharput/MediAsist.git
cd MediAsist

# Run regression tests
powershell -ExecutionPolicy Bypass -File .\Test-Windows-Regresyon.ps1

# Build the portable release EXE
powershell -ExecutionPolicy Bypass -File .\build-windows.ps1 -Version "10.30.0" -SkipInstaller
```
*(Remove the `-SkipInstaller` parameter to also generate an Inno Setup installer.)*

---

## Project Structure

```text
MediAsist/
├── desktop-next/                # Rust/Tauri 2 core and React/TypeScript interface
├── uygulama/                    # Application modules and supporting resources
├── tasarim/                     # Interface and icon design assets
├── docs/                        # Technical documentation and architecture notes
├── build-windows.ps1            # Windows release and build script
└── Test-Windows-Regresyon.ps1   # Windows regression test script
```

---

## Download

Visit the [Software Releases](https://github.com/mburakharput/Software-Releases) repository for published Windows installers.

---

## License

This project is licensed under the [MIT License](LICENSE).
