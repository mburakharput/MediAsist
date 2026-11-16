param(
    [switch]$Hafif,
    [string]$PythonPath = 'python'
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$prior = [Environment]::GetEnvironmentVariable('MEDIASIST_LIGHTWEIGHT_BUILD', 'Process')
try {
    if ($Hafif) {
        $env:MEDIASIST_LIGHTWEIGHT_BUILD = '1'
        Write-Host 'Hafif MediAsist: medya araçları EXE içine eklenmeyecek.'
    } else {
        Remove-Item Env:MEDIASIST_LIGHTWEIGHT_BUILD -ErrorAction SilentlyContinue
        & $PythonPath -B "$PSScriptRoot/AraclariHazirla.py"
        if ($LASTEXITCODE -ne 0) { throw 'Paket bileşenleri hazırlanamadı.' }
    }
    # Never allow an old full or lightweight build to contaminate this output.
    $output = Join-Path $projectRoot 'dist/MediAsist-Tasinabilir'
    $work = Join-Path $projectRoot 'build'
    if (Test-Path -LiteralPath $output) { Remove-Item -LiteralPath $output -Recurse -Force }
    & $PythonPath -m PyInstaller --noconfirm --clean --distpath "$projectRoot/dist" --workpath $work "$PSScriptRoot/MediAsist.spec"
    if ($LASTEXITCODE -ne 0) { throw 'MediAsist paketi oluşturulamadı.' }
    $exe = Join-Path $output 'MediAsist.exe'
    if (-not (Test-Path -LiteralPath $exe)) { throw 'Derlenen MediAsist.exe bulunamadı.' }
    Write-Host "Hazır: $exe"
} finally {
    if ($null -eq $prior) { Remove-Item Env:MEDIASIST_LIGHTWEIGHT_BUILD -ErrorAction SilentlyContinue }
    else { $env:MEDIASIST_LIGHTWEIGHT_BUILD = $prior }
}
