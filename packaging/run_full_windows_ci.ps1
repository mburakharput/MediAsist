param([ValidateSet('tests','build')][string]$Phase = 'tests', [int]$Shard = -1)
# Run acceptance in Microsoft's full API container, using only reviewed source.
$ErrorActionPreference = 'Stop'
try {
    py -3.13 packaging/ci_environment.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    py -3.13 packaging/restore_ci_overlay.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    if ($Phase -eq 'build') {
        py -3.13 packaging/ci_shards.py gate --plan ci-results/plan.json --evidence container-ci-results
    } else {
        py -3.13 packaging/ci_shards.py check --plan ci-results/plan.json --index $Shard
    }
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    py -3.13 packaging/prepare_vendor_tools.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    py -3.13 -m pip install -r requirements-build.txt
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $pythonHome = py -3.13 -c "import sys; print(sys.base_prefix)"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $pythonHome = $pythonHome.Trim()
    if ($pythonHome -ne 'C:\Python313') { throw 'Unexpected hosted Python location' }
    $scratch = Join-Path $PWD ('.ci-scratch-' + $env:CI_JOB_ID)
    if (Test-Path -LiteralPath $scratch) { throw 'Acceptance scratch directory already exists' }
    New-Item -ItemType Directory -Path $scratch | Out-Null
    $manifest = Get-Content packaging/github-ci-input-manifest.json -Raw | ConvertFrom-Json
    $paths = @($manifest.files.PSObject.Properties.Name)
    $paths += @('packaging/verify_ci_inputs.py','packaging/github-ci-input-manifest.json','packaging/ci_environment.py','packaging/ci_shards.py','ci-results/plan.json','tests/test_verify_ci_inputs.py')
    $tools = Get-Content build-dependency.json -Raw | ConvertFrom-Json
    foreach ($relative in $tools.files.PSObject.Properties.Name) { $paths += ('paketleme/araclar/' + $relative) }
    foreach ($relative in ($paths | Sort-Object -Unique)) {
        if ($relative -match '(^|/)\.\.?(/|$)' -or $relative.Contains('\') -or [IO.Path]::IsPathRooted($relative)) { throw 'Unsafe acceptance input path' }
        $destination = Join-Path $scratch $relative
        New-Item -ItemType Directory -Path (Split-Path $destination) -Force | Out-Null
        Copy-Item -LiteralPath $relative -Destination $destination
    }
    if ($Phase -eq 'build') {
        $plan = Get-Content ci-results/plan.json -Raw | ConvertFrom-Json
        foreach ($index in $plan.shards.PSObject.Properties.Name) {
            $destination = Join-Path $scratch ('ci-results/shard-' + $index)
            New-Item -ItemType Directory -Path $destination -Force | Out-Null
            Copy-Item -LiteralPath ('container-ci-results/shard-' + $index + '/result.json') -Destination (Join-Path $destination 'result.json')
        }
    }
    # No checkout metadata, profiles, tokens, or host environment are mounted.
    $image = (Get-Content ci-results/plan.json -Raw | ConvertFrom-Json).windows_image
    & powershell -NoProfile -File packaging/pull_windows_image.ps1 -TimeoutMinutes 60 -Image $image
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $digests = docker image inspect --format '{{json .RepoDigests}}' $image
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $pinnedImage = @($digests | ConvertFrom-Json)[0]
    if ($pinnedImage -notmatch '^mcr\.microsoft\.com/windows/server@sha256:[0-9a-f]{64}$') { throw 'Unexpected Microsoft image digest' }
    if ($pinnedImage -ne $image) { throw 'Container image differs from the test plan' }
    New-Item -ItemType Directory ci-diagnostics -Force | Out-Null
    $digests | Set-Content ci-diagnostics/acceptance-image-digests.json
    $inner = @'
$ErrorActionPreference = 'Stop'
try {
    Set-Location C:\work
    $python = 'C:\Python313\python.exe'
    & $python packaging/ci_environment.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $python packaging/verify_ci_inputs.py --manifest packaging/github-ci-input-manifest.json --report ci-diagnostics/source-inputs.json
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $python packaging/qt_dll_diagnostics.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    if ($env:MEDIASIST_CI_PHASE -eq 'tests') {
        & $python packaging/ci_shards.py qt-cleanup-check
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        & $python packaging/ci_shards.py run --plan ci-results/plan.json --index $env:MEDIASIST_CI_SHARD
        exit $LASTEXITCODE
    }
    if ($env:MEDIASIST_CI_PHASE -ne 'build') { throw 'Unknown acceptance phase' }
    & $python packaging/ci_shards.py gate --plan ci-results/plan.json --evidence ci-results
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $compilerInstaller = Join-Path $env:TEMP 'innosetup-6.7.3.exe'
    Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/jrsoftware/issrc/releases/download/is-6_7_3/innosetup-6.7.3.exe' -OutFile $compilerInstaller -TimeoutSec 120
    if ((Get-FileHash -LiteralPath $compilerInstaller -Algorithm SHA256).Hash.ToLowerInvariant() -ne '9c73c3bae7ed48d44112a0f48e66742c00090bdb5bef71d9d3c056c66e97b732') { throw 'Inno Setup download checksum mismatch' }
    $signature = Get-AuthenticodeSignature -LiteralPath $compilerInstaller
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'Pyrsys B\.V\.') { throw 'Inno Setup publisher signature mismatch' }
    $compilerDirectory = Join-Path $env:TEMP 'MediAsist-CI-Inno'
    $install = Start-Process -FilePath $compilerInstaller -ArgumentList @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',('/DIR="' + $compilerDirectory + '"')) -WindowStyle Hidden -PassThru
    $null = $install.Handle
    if (-not $install.WaitForExit(300000)) { $install.Kill(); throw 'Compiler installation timed out' }
    $install.WaitForExit()
    if ($null -eq $install.ExitCode) { throw 'Compiler installer exit code unavailable' }
    if ($install.ExitCode -ne 0) { exit $install.ExitCode }
    $env:INNO_COMPILER = Join-Path $compilerDirectory 'ISCC.exe'
    & $python packaging/ci_shards.py build --plan ci-results/plan.json --evidence ci-results
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host 'All shard evidence, EXE, installer, reinstall and synthetic patch checks passed; publication remains blocked.'
    exit 0
} catch { Write-Host $_; exit 1 }
'@
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($inner))
    $env:MEDIASIST_CI_PHASE = $Phase
    $env:MEDIASIST_CI_SHARD = [string]$Shard
    $arguments = @('run','--rm','--isolation=process','--mount',('type=bind,source=' + $pythonHome + ',target=C:\Python313,readonly'),'--mount',('type=bind,source=' + $scratch + ',target=C:\work'),'-w','C:\work')
    foreach ($name in @('GITLAB_CI','CI_SERVER_HOST','CI_RUNNER_ID','CI_PROJECT_PATH','CI_RUNNER_DESCRIPTION','CI_RUNNER_TAGS','CI_JOB_ID','CI_COMMIT_SHA','CI_PIPELINE_ID','CI_DISPOSABLE_ENVIRONMENT','CI_SHARED_ENVIRONMENT','MEDIASIST_CI_PHASE','MEDIASIST_CI_SHARD')) {
        $value = [Environment]::GetEnvironmentVariable($name)
        # Docker reads the existing host value by name. This preserves embedded
        # JSON quotes under both legacy Windows PowerShell and PowerShell 7.
        if ($null -ne $value) { $arguments += @('--env',$name) }
    }
    $arguments += @('--env','QT_QPA_PLATFORM=offscreen','--env','PYTHONUTF8=1',$pinnedImage,'powershell','-NoProfile','-EncodedCommand',$encoded)
    & docker @arguments
    $result = $LASTEXITCODE
    foreach ($folder in @('ci-diagnostics','ci-results','candidate-release','acceptance-artifacts')) {
        $produced = Join-Path $scratch $folder
        if (Test-Path -LiteralPath $produced) { Copy-Item -LiteralPath $produced -Destination ('container-' + $folder) -Recurse }
    }
    exit $result
} catch { Write-Host $_; exit 1 }
