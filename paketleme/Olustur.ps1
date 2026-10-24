$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
python -B "$PSScriptRoot/AraclariHazirla.py"
if ($LASTEXITCODE -ne 0) { throw 'Paket bileşenleri hazırlanamadı.' }
python -m PyInstaller --noconfirm --clean --distpath "$projectRoot/dist" --workpath "$projectRoot/build" "$PSScriptRoot/MediAsist.spec"
if ($LASTEXITCODE -ne 0) { throw 'MediAsist paketi oluşturulamadı.' }
Write-Host "Hazır: $projectRoot/dist/MediAsist-Tasinabilir/MediAsist.exe"
