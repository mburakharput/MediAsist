# Compatibility entry point: the repository-root builder is authoritative.
param(
    [string]$Version,
    [switch]$Tam,
    [switch]$TestleriCalistir,
    [string]$PythonPath = 'py'
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($Version)) {
    $config = Get-Content -LiteralPath (Join-Path $root 'release-config.json') -Raw | ConvertFrom-Json
    $Version = $config.version
}
& (Join-Path $root 'build-windows.ps1') -Version $Version -Tam:$Tam -TestleriCalistir:$TestleriCalistir -PythonPath $PythonPath
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
