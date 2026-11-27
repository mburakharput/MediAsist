# YALNIZ kaynagin kendi kopyasinda calistirilir. Yukleme/imza/yayin ASLA yok.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$Version,
    [switch]$BuildExe,
    [switch]$CompileSetup,
    [string]$ISCC = ''
)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
Push-Location -LiteralPath $root
try {
    if (-not $BuildExe -and -not $CompileSetup) {
        throw 'Islem secilmedi. -BuildExe ve/veya -CompileSetup secin.'
    }
    if ($Version -notmatch '^[0-9]+(\.[0-9]+){2,3}$') { throw 'Surum X.Y.Z veya X.Y.Z.W olmali.' }
    if ($BuildExe) {
        & (Join-Path $root 'build-windows.ps1') -Version $Version -TestleriCalistir
        if ($LASTEXITCODE -ne 0) { throw 'EXE derlemesi basarisiz.' }
        $exe = Join-Path $root 'dist\MediAsist.exe'
        if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw 'MediAsist.exe yok.' }
        Write-Host "EXE dogrulandi: $exe"
    }
    if ($CompileSetup) {
        $exe = Join-Path $root 'dist\MediAsist.exe'
        if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) {
            throw 'Setup icin once dist\MediAsist.exe gerekir. -BuildExe secin veya once EXE derleyin.'
        }
        if ($ISCC) { $compiler = $ISCC }
        else {
            $command = Get-Command ISCC.exe -ErrorAction SilentlyContinue
            if ($command) { $compiler = $command.Source }
            else { throw 'ISCC.exe bulunamadi. -ISCC ile tam dosya yolunu verin.' }
        }
        if (-not (Test-Path -LiteralPath $compiler -PathType Leaf)) {
            throw "Inno Setup derleyicisi bulunamadi: $compiler"
        }
        & $compiler "/DAppVersion=$Version" (Join-Path $root 'paketleme\MediAsist-Setup.iss')
        if ($LASTEXITCODE -ne 0) { throw 'Setup derlemesi basarisiz.' }
        $setup = Join-Path $root "release\MediAsist-$Version-Setup-x64.exe"
        if (-not (Test-Path -LiteralPath $setup -PathType Leaf)) { throw 'Beklenen Setup EXE yok.' }
        $hash = (Get-FileHash -LiteralPath $setup -Algorithm SHA256).Hash
        Write-Host "SETUP DERLENDI (KURULMADI): $setup"
        Write-Host "SHA256: $hash"
    }
    Write-Host 'DIKKAT: Bu islem kurulum, guncelleme, imzalama veya yayin yapmadi.'
} finally { Pop-Location }
