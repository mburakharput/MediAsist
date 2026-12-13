[CmdletBinding()]
param(
    [switch]$Build,
    [switch]$Setup,
    [string]$Version,
    [string]$UpdateRepository
)
$ErrorActionPreference = 'Stop'
if ($Setup -and -not $Build) { throw 'Setup requires Build' }
Push-Location (Join-Path $PSScriptRoot 'desktop-next')
try {
    & npm.cmd ci
    if ($LASTEXITCODE -ne 0) { throw 'npm ci failed' }
    & npm.cmd run typecheck
    if ($LASTEXITCODE -ne 0) { throw 'TypeScript failed' }
    & npm.cmd test
    if ($LASTEXITCODE -ne 0) { throw 'Frontend tests failed' }
    & npm.cmd run build
    if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed' }
    & cargo test --locked --manifest-path src-tauri/Cargo.toml
    if ($LASTEXITCODE -ne 0) { throw 'Rust tests failed' }
    if ($Build) {
        $ArgsForBuild = @{ SkipInstaller = (-not $Setup) }
        if ($PSBoundParameters.ContainsKey('Version')) { $ArgsForBuild.Version = $Version }
        if ($PSBoundParameters.ContainsKey('UpdateRepository')) { $ArgsForBuild.UpdateRepository = $UpdateRepository }
        & (Join-Path $PSScriptRoot 'build-windows.ps1') @ArgsForBuild
    }
} finally { Pop-Location }
