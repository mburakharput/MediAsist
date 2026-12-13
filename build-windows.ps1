[CmdletBinding()]
param(
    [string]$Version,
    [switch]$SkipInstaller,
    [string]$UpdateRepository
)
$ErrorActionPreference = 'Stop'
# Entry point for PackPilot and local Windows builds. The canonical recipe owns output verification.
& (Join-Path $PSScriptRoot 'desktop-next\packaging\build-rust-windows.ps1') @PSBoundParameters
