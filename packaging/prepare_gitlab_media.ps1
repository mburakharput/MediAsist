# Run only in the disposable GitLab.com Windows shared runner.
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT' -or $env:GITLAB_CI -ne 'true' -or $env:CI_SERVER_HOST -ne 'gitlab.com' -or $env:CI_DISPOSABLE_ENVIRONMENT -ne 'true' -or $env:CI_RUNNER_DESCRIPTION -notmatch '^(k8s\.)?saas-windows-medium-amd64\.runners-manager\.gitlab\.com$') {
    throw 'Hosted disposable GitLab Windows runner required'
}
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
