# Run only in the disposable GitLab.com Windows shared runner.
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT' -or $env:GITLAB_CI -ne 'true' -or $env:CI_SERVER_HOST -ne 'gitlab.com') {
    throw 'Hosted disposable GitLab Windows runner required'
}
py -3.13 packaging/ci_environment.py
if ($LASTEXITCODE -ne 0) { throw 'Hosted disposable GitLab Windows runner required' }
New-Item -ItemType Directory -Force ci-diagnostics | Out-Null
Import-Module ServerManager
$feature = Get-WindowsFeature -Name Server-Media-Foundation
if (-not $feature) { throw 'Media Foundation feature is unavailable' }
$feature | Format-List Name,InstallState
$feature | Select-Object Name,InstallState | ConvertTo-Json | Set-Content ci-diagnostics/media-feature-before.json
# Evidence: job 17557057750, Qt6Multimedia.dll -> AVRT.dll; plugins -> MF/EVR/dxva2.
if (-not $feature.Installed) {
    $result = Install-WindowsFeature -Name Server-Media-Foundation -ErrorAction Stop
    $result | Format-List *
    $result | Select-Object Success,RestartNeeded,ExitCode | ConvertTo-Json | Set-Content ci-diagnostics/media-feature-install.json
    if (-not $result.Success) { throw 'Media Foundation installation failed' }
    if ($result.RestartNeeded -eq 'Yes') { throw 'Runner image requires restart; stop instead of reporting success' }
}

