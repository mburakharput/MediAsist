<#
.SYNOPSIS
  MediAsist Windows EXE build; lightweight media tools by default.
.EXAMPLE
  .\build-windows.ps1 -Version 2026.10.28.2
.EXAMPLE
  .\build-windows.ps1 -Version 1.0.0 -Tam
.EXAMPLE
  .\build-windows.ps1 -Version 1.0.0 -TestleriCalistir
.NOTES
  No Inno Setup, installer creation, signing or publishing.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Version,
    [string]$PythonPath = 'py',
    [switch]$Tam,
    [switch]$TestleriCalistir
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($Version) -or
    $Version -cnotmatch '^(0|[1-9][0-9]{0,3})(\.(0|[1-9][0-9]{0,3})){2,3}$') {
    throw 'Sürüm zorunludur: X.Y.Z veya X.Y.Z.W (örnek: .\build-windows.ps1 -Version 1.0.0)'
}
foreach ($part in $Version.Split('.')) {
    if ([int]$part -gt 65535) { throw 'Windows sürüm alanları 65535 değerini geçemez.' }
}
$pyArgs = @()
if ($PythonPath -eq 'py') { $pyArgs = @('-3') }
if (-not (Get-Command $PythonPath -ErrorAction SilentlyContinue) -and
    -not (Test-Path -LiteralPath $PythonPath -PathType Leaf)) {
    throw "Python bulunamadı: $PythonPath. -PythonPath ile python.exe yolunu verin."
}
$dist = Join-Path $root 'dist'
$output = $dist
$resource = Join-Path $root 'build\mediasist-exe-version.txt'
$updateConfig = Join-Path $root 'uygulama\update_config.py'
$sourceManifest = Join-Path $root 'paketleme\surum.json'
$originalUpdate = [IO.File]::ReadAllBytes($updateConfig)
$originalManifest = [IO.File]::ReadAllBytes($sourceManifest)
$priorLight = [Environment]::GetEnvironmentVariable('MEDIASIST_LIGHTWEIGHT_BUILD', 'Process')
$priorResource = [Environment]::GetEnvironmentVariable('MEDIASIST_EXE_VERSION_RESOURCE', 'Process')
$originalDirectory = Get-Location
try {
    Set-Location -LiteralPath $root
    if ($Tam) {
        Remove-Item Env:MEDIASIST_LIGHTWEIGHT_BUILD -ErrorAction SilentlyContinue
        Write-Host 'Tam paket: medya araçları dahil.'
    } else {
        $env:MEDIASIST_LIGHTWEIGHT_BUILD = '1'
        Write-Host 'Varsayılan hafif paket: medya araçları EXE içine alınmayacak.'
    }
    $env:MEDIASIST_EXE_VERSION_RESOURCE = $resource

    # A build must never silently omit the official portable-archive reader.
    & $PythonPath @pyArgs -B (Join-Path $root 'packaging\verify_media_build_dependencies.py')
    if ($LASTEXITCODE -ne 0) {
        throw 'Gerekli derleme/bileşen bağımlılıkları eksik veya yanlış sürümde.'
    }

    & $PythonPath @pyArgs -B (Join-Path $root 'packaging\prepare_exe_version.py') $root $Version $resource
    if ($LASTEXITCODE -ne 0) { throw 'Sürüm ve Windows ürün sürümü hazırlanamadı.' }

    if ($TestleriCalistir) {
        & $PythonPath @pyArgs -m unittest discover -s (Join-Path $root 'update_tests') -v
        if ($LASTEXITCODE -ne 0) { throw 'Güncelleme güvenlik testleri başarısız.' }
        & $PythonPath @pyArgs (Join-Path $root 'packaging\pr_tests.py') --all
        if ($LASTEXITCODE -ne 0) { throw 'Uygulama regresyon testleri başarısız.' }
    }
    if ($Tam) {
        & $PythonPath @pyArgs -B (Join-Path $root 'paketleme\AraclariHazirla.py')
        if ($LASTEXITCODE -ne 0) { throw 'Medya araçları hazırlanamadı.' }
    }

    if (Test-Path -LiteralPath $dist) {
        $item = Get-Item -LiteralPath $dist -Force
        if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw 'dist bir bağlantı/reparse point; güvenli silme yapılamaz.'
        }
        Remove-Item -LiteralPath $dist -Recurse -Force
    }
    & $PythonPath @pyArgs -m PyInstaller --noconfirm --clean --distpath $dist --workpath (Join-Path $root 'build') (Join-Path $root 'paketleme\MediAsist.spec')
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller EXE derlemesi başarısız.' }

    $exe = Join-Path $output 'MediAsist.exe'
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) {
        throw 'Beklenen MediAsist.exe çıktısı bulunamadı.'
    }
    if (-not $Tam) {
        # Installed-file checks are not enough: the frozen EXE must open its
        # component panel with NO external media binaries on disposable data.
        & $PythonPath @pyArgs -B (Join-Path $root 'packaging\smoke_windows.py')
        if ($LASTEXITCODE -ne 0) {
            throw 'Hafif EXE çevrimdışı Bileşenler sağlık kontrolünden geçemedi.'
        }
    }
    if (-not $Tam -and (Test-Path -LiteralPath (Join-Path $output '_internal\araclar'))) {
        throw 'Hafif pakette medya araçları bulundu; derleme reddedildi.'
    }
    $config = Get-Content -LiteralPath (Join-Path $root 'windows-build.json') -Raw | ConvertFrom-Json
    if ($config.executable -ne 'MediAsist.exe') {
        throw 'windows-build.json executable değeri derlenen dosyayla eşleşmiyor.'
    }
    Write-Host "Hazır: $exe"
    Write-Host "Sürüm: $Version; Mod: $(if ($Tam) { 'tam' } else { 'hafif' })"
} catch {
    Write-Error ("MediAsist derlemesi başarısız: " + $_.Exception.Message)
    exit 1
} finally {
    [IO.File]::WriteAllBytes($updateConfig, $originalUpdate)
    [IO.File]::WriteAllBytes($sourceManifest, $originalManifest)
    if ($null -eq $priorLight) {
        Remove-Item Env:MEDIASIST_LIGHTWEIGHT_BUILD -ErrorAction SilentlyContinue
    } else { $env:MEDIASIST_LIGHTWEIGHT_BUILD = $priorLight }
    if ($null -eq $priorResource) {
        Remove-Item Env:MEDIASIST_EXE_VERSION_RESOURCE -ErrorAction SilentlyContinue
    } else { $env:MEDIASIST_EXE_VERSION_RESOURCE = $priorResource }
    Set-Location -LiteralPath $originalDirectory.Path
}
