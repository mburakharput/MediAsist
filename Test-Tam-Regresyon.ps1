[CmdletBinding()]
param(
    [ValidateSet('Full')][string]$Suite = 'Full',
    [switch]$InstallDependencies,
    [ValidateRange(5,3600)][int]$TimeoutSeconds = 180
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $root
$py = Get-Command py -ErrorAction SilentlyContinue
if ($py) {
    $exe = $py.Source
    $prefix = $null
    foreach ($version in @('3.13','3.14')) {
        $previousErrorAction = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        $probe = @(& $exe "-$version" --version 2>&1)
        $probeExitCode = $LASTEXITCODE
        $ErrorActionPreference = $previousErrorAction
        $probeText = ($probe | Out-String).Trim()
        if ($probeExitCode -eq 0 -and $probeText -match "^Python\s+$([regex]::Escape($version))(\.\d+)?$") {
            $prefix = @("-$version")
            $detectedVersion = $probeText
            break
        }
    }
    if (!$prefix) { Write-Error 'Python 3.13 or 3.14 was not found'; exit 2 }
    Write-Output $detectedVersion
}
else {
    $py = Get-Command python -ErrorAction SilentlyContinue
    if (!$py) { Write-Error 'Python 3 was not found'; exit 2 }
    $exe = $py.Source; $prefix = @()
    $versionOutput = & $exe --version 2>&1
    $versionExitCode = $LASTEXITCODE
    $versionText = ($versionOutput | Out-String).Trim()
    if ($versionExitCode -ne 0 -or $versionText -notmatch '^Python 3\.(13|14)(\.\d+)?$') { Write-Error 'Python 3.13 or 3.14 was not found'; exit 2 }
    Write-Output $versionText
}

if ($InstallDependencies -and (Test-Path -LiteralPath (Join-Path $root 'requirements-build.txt'))) {
    & $exe @prefix -m pip install -r (Join-Path $root 'requirements-build.txt')
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
& $exe @prefix (Join-Path $root 'Test-Tam-Regresyon.py') --timeout $TimeoutSeconds
exit $LASTEXITCODE
