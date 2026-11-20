# Read-only dependency probe using Microsoft's full Windows Server container.
$ErrorActionPreference = 'Stop'
try {
    if ($env:OS -ne 'Windows_NT' -or $env:GITLAB_CI -ne 'true' -or $env:CI_SERVER_HOST -ne 'gitlab.com') { throw 'GitLab Windows CI required' }
    if ($env:CI_RUNNER_ID -ne '55554958') { throw 'Unexpected runner ID' }
    if ($env:CI_PROJECT_PATH -ne 'mediasist-builds/mediasist-windows-probe') { throw 'Unexpected project path' }
    if ($env:CI_RUNNER_DESCRIPTION -ne 'k8s.saas-windows-medium-amd64.runners-manager.gitlab.com') { throw 'Unexpected runner description' }
    $runnerTags = ConvertFrom-Json -InputObject $env:CI_RUNNER_TAGS
    if ($runnerTags -notcontains 'saas-windows-medium-amd64') { throw 'Unexpected runner tags' }
    if ($env:CI_JOB_ID -notmatch '^[0-9]+$') { throw 'Missing job identity' }
    $image = 'mcr.microsoft.com/windows/server:ltsc2022'
    New-Item -ItemType Directory -Path ci-diagnostics -Force | Out-Null
    docker version
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    docker pull $image
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $digests = docker image inspect --format '{{json .RepoDigests}}' $image
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $digests | Set-Content ci-diagnostics/windows-server-image-digests.json
    Write-Host ('Image digests: ' + $digests)
    $inner = @'
$ErrorActionPreference = 'Stop'
try {
    Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; public static class NativeMediaProbe { [DllImport("kernel32.dll", SetLastError=true, CharSet=CharSet.Unicode)] public static extern IntPtr LoadLibraryExW(string path, IntPtr file, uint flags); [DllImport("kernel32.dll")] public static extern bool FreeLibrary(IntPtr module); }'
    $results = @()
    foreach ($name in @('avrt.dll','mfplat.dll','mf.dll','mfreadwrite.dll','dxva2.dll','evr.dll')) {
        $path = Join-Path $env:WINDIR ('System32/' + $name)
        $exists = Test-Path -LiteralPath $path
        $handle = [NativeMediaProbe]::LoadLibraryExW($path,[IntPtr]::Zero,0x800)
        $errorCode = [Runtime.InteropServices.Marshal]::GetLastWin32Error()
        $loaded = $handle -ne [IntPtr]::Zero
        $results += [ordered]@{ dll=$name; exists=$exists; loaded=$loaded; error_code=$(if ($loaded) {0} else {$errorCode}) }
        if ($loaded) { [NativeMediaProbe]::FreeLibrary($handle) | Out-Null }
    }
    $results | ConvertTo-Json -Depth 3
    if (@($results | Where-Object { -not $_.loaded }).Count -ne 0) { exit 1 }
    exit 0
} catch { Write-Host $_; exit 1 }
'@
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($inner))
    # No host directory, account data or credentials are mounted into the container.
    docker run --rm --isolation=process $image powershell -NoProfile -EncodedCommand $encoded
    exit $LASTEXITCODE
} catch { Write-Host $_; exit 1 }
